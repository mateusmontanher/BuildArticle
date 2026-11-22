"""Disposable, causal P and Transformer KT fitting. No checkpoints are created."""

import csv
import importlib
import math
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.identity.mapping import read_json, rows, verify
from buildarticle.data.micro_pilot_sample import MAX_EVENTS, SEED, TRACKS
from buildarticle.data.splits import student_ref_of

LENGTH = 16
WIDTH = 32
HEADS = 4
LAYERS = 1
FF = 64
DROPOUT = 0.0
BATCH = 16
MAX_BATCHES = 24
HALF_LIFE_DAYS = 7
PRIOR_STRENGTH = 5


@dataclass(frozen=True)
class Observation:
    student: str
    subject: str
    day: float
    session: int
    sequence: int
    outcome: int
    duration: float | None


@dataclass(frozen=True)
class Example:
    query: Observation
    history: tuple[Observation, ...]


def histories(path: Path) -> list[Example]:
    students: dict[str, list[Observation]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if not row["offline_training_subject"] or row["y_exercise"] not in {"0", "1"}:
                continue
            students[row["student_alias"]].append(
                Observation(
                    row["student_alias"],
                    row["offline_training_subject"],
                    float(row["day_relative"]),
                    int(row["session_index"]),
                    int(row["sequence_index"]),
                    int(row["y_exercise"]),
                    float(row["response_time"]) if row["response_time"] else None,
                )
            )
    for sequence in students.values():
        sequence.sort(key=lambda e: (e.day, e.sequence))
    return [
        Example(now, tuple(past for past in sequence[:i] if past.day < now.day))
        for sequence in students.values()
        for i, now in enumerate(sequence)
    ]


def calibration(data: Path) -> dict[str, Any]:
    """Estimate a train-only fixed prior and duration median from disjoint long histories."""
    split = read_json(data / "manifests/split-v1.json")
    file = data / "manifests/split-v1.csv"
    verify(file, split["csv_sha256"])
    with file.open(encoding="utf-8", newline="") as stream:
        refs = {
            r["student_ref"]
            for r in csv.DictReader(stream)
            if r["split"] == "train" and r["track"] in TRACKS
        }
    meta = read_json(data / "interim/slam/manifest.json")
    counts: Counter[str] = Counter()
    outcomes: dict[str, Counter[int]] = defaultdict(Counter)
    times: dict[str, Counter[float]] = defaultdict(Counter)
    for track in TRACKS:
        description = meta["tracks"][track]["outputs"]["exercises"]
        path = data / "interim/slam" / description["path"]
        verify(path, description["sha256"])
        for row in rows(path):
            if row["partition"] != "train":
                continue
            ref = student_ref_of(row["student_id"])
            if ref not in refs:
                continue
            counts[ref] += 1
            if row["format"] not in {"reverse_translate", "reverse_tap"}:
                continue
            value = row["y_exercise"]
            if value in (0, 1):
                outcomes[ref][value] += 1
            if row["duration_seconds"] is not None:
                times[ref][row["duration_seconds"]] += 1
    pooled_outcomes: Counter[int] = Counter()
    pooled_times: Counter[float] = Counter()
    for ref, count in counts.items():
        if count > MAX_EVENTS:
            pooled_outcomes.update(outcomes[ref])
            pooled_times.update(times[ref])
    return {
        "pi_train": pooled_outcomes[1] / pooled_outcomes.total(),
        "response_time_median": statistics.median(pooled_times.elements()),
        "observations": pooled_outcomes.total(),
        "students": sum(count > MAX_EVENTS for count in counts.values()),
    }


def features(example: Example, prior: float, imputed_time: float) -> tuple[float, ...]:
    now = example.query
    same = [p for p in example.history if p.subject == now.subject]
    n = len(same)

    def alpha(events: list[Observation]) -> float:
        return (sum(e.outcome for e in events) + PRIOR_STRENGTH * prior) / (
            len(events) + PRIOR_STRENGTH
        )

    recency = 1 - 2 ** (-(now.day - same[-1].day) / HALF_LIFE_DAYS) if same else 0.0
    durations = [e.duration for e in same if e.duration is not None]
    duration = statistics.fmean(durations) if durations else imputed_time
    variability = (
        sum(a.outcome != b.outcome for a, b in zip(same[:-1], same[1:], strict=True)) / (n - 1)
        if n >= 2
        else 0.0
    )
    previous = [e for e in same if e.session < now.session]
    lesson_delta = 0.0
    if previous:
        session = previous[-1].session
        lesson_delta = alpha(previous) - alpha([e for e in previous if e.session < session])
    return alpha(same), recency, duration, variability, lesson_delta


def window(example: Example, ids: dict[str, int]) -> tuple[list[list[float]], int]:
    sequence = example.history[-(LENGTH - 1) :]
    values: list[list[float]] = []
    last = sequence[0].day if sequence else example.query.day
    for row in sequence:
        duration = math.log1p(row.duration) if row.duration is not None else 0.0
        values.append(
            [
                ids[row.subject],
                row.outcome + 1,
                duration,
                float(row.duration is None),
                math.log1p(row.day - last),
            ]
        )
        last = row.day
    index = len(values)
    values.append([ids[example.query.subject], 0, 0, 1, math.log1p(example.query.day - last)])
    values.extend([[0, 0, 0, 0, 0] for _ in range(LENGTH - len(values))])
    return values, index


class KT:
    def __init__(self, torch: Any, n_subjects: int, device: Any) -> None:
        nn = torch.nn
        self.modules = nn.ModuleDict(
            {
                "subject": nn.Embedding(n_subjects + 1, WIDTH, padding_idx=0),
                "outcome": nn.Embedding(3, WIDTH, padding_idx=0),
                "position": nn.Embedding(LENGTH, WIDTH),
                "numeric": nn.Linear(3, WIDTH),
                "encoder": nn.TransformerEncoder(
                    nn.TransformerEncoderLayer(WIDTH, HEADS, FF, DROPOUT, batch_first=True),
                    num_layers=LAYERS,
                    enable_nested_tensor=False,
                ),
                "output": nn.Linear(WIDTH, 1),
            }
        ).to(device)
        self.positions = torch.arange(LENGTH, device=device)
        self.causal = self.positions[None, :] > self.positions[:, None]

    def logits(self, data: Any, padding: Any) -> Any:
        components = self.modules
        x = (
            components["subject"](data[..., 0].long())
            + components["outcome"](data[..., 1].long())
            + components["numeric"](data[..., 2:])
            + components["position"](self.positions)
        )
        return components["output"](
            components["encoder"](x, mask=self.causal, src_key_padding_mask=padding)
        ).squeeze(-1)


def update(torch: Any, model: Any, optimizer: Any, logits: Any, targets: Any) -> float:
    if logits.shape != targets.shape or not bool(torch.isfinite(logits).all()):
        raise ValueError("invalid logits")
    probs = logits.detach().sigmoid()
    if not bool(((probs >= 0) & (probs <= 1)).all()):
        raise ValueError("invalid probability")
    loss = torch.nn.functional.binary_cross_entropy_with_logits(logits, targets)
    if not bool(torch.isfinite(loss)):
        raise ValueError("nonfinite loss")
    optimizer.zero_grad()
    loss.backward()
    if not all(
        p.grad is not None and bool(torch.isfinite(p.grad).all()) for p in model.parameters()
    ):
        raise ValueError("missing or nonfinite gradient")
    optimizer.step()
    return float(loss.detach().item())


def smoke(
    examples: list[Example], prior: float, imputed_time: float, *, force_cpu: bool = False
) -> dict[str, Any]:
    if len(examples) < 8 or len({e.query.outcome for e in examples}) < 2:
        return {"status": "insufficient_observations", "examples": len(examples)}
    torch = importlib.import_module("torch")
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    device = torch.device("cuda" if not force_cpu and torch.cuda.is_available() else "cpu")
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    targets = torch.tensor([e.query.outcome for e in examples], dtype=torch.float32, device=device)
    x = torch.tensor(
        [features(e, prior, imputed_time) for e in examples], dtype=torch.float32, device=device
    )
    start = time.perf_counter()
    linear = torch.nn.Linear(5, 1).to(device)
    torch.nn.init.zeros_(linear.weight)
    torch.nn.init.zeros_(linear.bias)
    optimizer = torch.optim.SGD(linear.parameters(), lr=0.001)
    p_losses = [update(torch, linear, optimizer, linear(x).squeeze(-1), targets) for _ in range(4)]
    p_seconds = time.perf_counter() - start

    start = time.perf_counter()
    ids = {tag: i for i, tag in enumerate(sorted({e.query.subject for e in examples}), 1)}
    kt = KT(torch, len(ids), device)
    optimizer = torch.optim.AdamW(kt.modules.parameters(), lr=0.001)
    windows = [window(e, ids) for e in examples]
    tensor = torch.tensor([x[0] for x in windows], dtype=torch.float32, device=device)
    index = torch.tensor([x[1] for x in windows], device=device)
    padding = kt.positions[None, :] > index[:, None]
    if not bool(
        (
            tensor[torch.arange(len(examples), device=device), index, 1:4]
            == torch.tensor([0, 0, 1], device=device)
        ).all()
    ):
        raise ValueError("query contains an observed outcome or duration")
    # An active future token must not change logits at the preceding query position.
    with torch.no_grad():
        control = tensor[:1].clone()
        control[0, 1] = control[0, 0]
        changed = control.clone()
        changed[0, 1, 1] = (control[0, 1, 1] + 1) % 3
        mask = kt.positions[None, :] > 1
        if not bool(
            torch.allclose(
                kt.logits(control, mask)[0, 0], kt.logits(changed, mask)[0, 0], atol=1e-6, rtol=1e-6
            )
        ):
            raise ValueError("causal attention check failed")
    kt_losses = []
    indices = torch.randperm(len(examples), device=device)
    for batch in indices.split(BATCH)[:MAX_BATCHES]:
        logits = kt.logits(tensor[batch], padding[batch])
        selected = logits[torch.arange(len(batch), device=device), index[batch]]
        kt_losses.append(update(torch, kt.modules, optimizer, selected, targets[batch]))
    return {
        "status": "ok",
        "examples": len(examples),
        "students": len({e.query.student for e in examples}),
        "positive_targets": int(targets.sum().item()),
        "device": str(device),
        "torch": str(torch.__version__),
        "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
        "peak_gpu_bytes": torch.cuda.max_memory_allocated(device)
        if device.type == "cuda"
        else None,
        "p": {
            "losses": p_losses,
            "elapsed_seconds": round(p_seconds, 4),
            "examples_per_step": len(examples),
        },
        "kt": {
            "losses": kt_losses,
            "elapsed_seconds": round(time.perf_counter() - start, 4),
            "config": {
                "length": LENGTH,
                "width": WIDTH,
                "heads": HEADS,
                "layers": LAYERS,
                "ff": FF,
                "dropout": DROPOUT,
                "batch_size": BATCH,
            },
            "batches": len(kt_losses),
            "history_windows_nonempty": sum(bool(e.history) for e in examples),
            "max_history_tokens": max(i for _, i in windows),
            "causal_mask_check": True,
        },
        "cold_starts": sum(
            not any(p.subject == e.query.subject for p in e.history) for e in examples
        ),
    }
