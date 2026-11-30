"Package the reserved evaluation with an aggregate report and independent audit."

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from p_experimental import read, restricted
from p_figures import HTML
from p_integrity import sha
from p_train import ROOT, dump


def number(x: float) -> str:
    return f"{x:.6f}".replace(".", ",")


def interval(x: list[float]) -> str:
    return "[" + "; ".join(map(number, x)) + "]"


def report(run: Path) -> None:
    d = read(run / "reserved_metrics.json")
    inv = read(run / "pt4_final_inventory.json")
    main = d["overall"]
    overall = main["contrasts"]["FULL_adaptation"]
    after = d["time"][">20"]
    late = after["contrasts"]["FULL_adaptation"]
    change = d["paired_late_minus_early"]["FULL"]
    clones = read(run / "reserved_clone_statistics.json")["all"]["FULL"]
    history_change = d["paired_extensive_minus_intermediate"]["DROP_E_frozen"]
    baseline_gain = main["arms"]["A_RAW"]["micro"][0] - main["arms"]["FULL_FROZEN"]["micro"][0]
    horizon = read(run / "reserved_longitudinal.json")
    rows = [
        "# Avaliação final reservada de P",
        "",
        "## População e integridade",
        "",
        f"PROJECT_TEST reúne {inv['students']} estudantes, "
        f"{inv['store']['counts']['events']} tentativas, "
        f"{d['snapshots']} snapshots, {main['n']} alvos H=1 e {main['errors']} erros.",
        "PT3 foi congelado antes do acesso. O FULL global e os seis modelos-base ficaram fixos.",
        "O replay usou eta=0,05 e lambda=1, escolhidos exclusivamente na validacao.",
        "",
        "## H=1",
        "",
        "| Braco | Log Loss micro | Brier micro | Log Loss macro |",
        "| --- | ---: | ---: | ---: |",
    ]
    for arm, s in main["arms"].items():
        rows.append(
            f"| {arm} | {number(s['micro'][0])} | {number(s['micro'][1])} "
            f"| {number(s['macro'][0])} |"
        )
    rows.extend(
        [
            "",
            f"O FULL congelado reduziu a Log Loss frente a Alpha bruto em {number(baseline_gain)}.",
            "Alpha teve a maior contribuição condicional entre os atributos. "
            "E_star ajudou em 1–19 e teve estimativa próxima de zero em 20+.",
            f"A mudança pareada de E_star entre 20+ e 1–19 foi "
            f"{number(history_change['micro'][0])}, "
            f"IC95% nominal {interval(history_change['micro_nominal_95'][0])}.",
            "Os contrastes de interação mostram que a adaptação reduziu a contribuição "
            "condicional de Alpha nos dois estratos principais.",
        ]
    )
    rows.extend(
        [
            "",
            "## Histórico e ablação",
            "",
            "Diferencas de Log Loss micro DROP menos FULL. Valores positivos favorecem o atributo.",
            "",
            "| Atributo | Congelado 1-19 | Congelado 20+ | Online 1-19 | Online 20+ |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for arm in ("DROP_A", "DROP_E", "DROP_V", "DROP_T"):
        values = [
            d["history"][h]["contrasts"][f"{arm}_{mode}"]["micro"][0]
            for mode in ("frozen", "online")
            for h in ("1-19", "20+")
        ]
        rows.append("| " + arm + " | " + " | ".join(map(number, values)) + " |")
    rows.extend(
        [
            "",
            "O JSON separa recalibração de Alpha, atributos adicionais, "
            "interacoes com personalizacao e contrastes pareados por extensao de historico.",
            "",
            "## Adaptacao e tempo",
            "",
            f"FULL congelado menos online, Log Loss micro: {number(overall['micro'][0])}; "
            f"IC95% nominal {interval(overall['nominal_95']['micro'][0])}.",
            f"Depois do dia 20: {after['n']} alvos em {after['students']} estudantes; "
            f"ganho {number(late['micro'][0])}, IC95% {interval(late['nominal_95']['micro'][0])}.",
            f"Mudanca pareada pos menos pre, {change['students']} estudantes: "
            f"{number(change['micro'][0])}; IC95% {interval(change['micro_nominal_95'][0])}.",
            "Os intervalos micro incluem zero no total e no contraste temporal. "
            "O teste não estabelece que a adaptação melhora o FULL.",
            f"FULL, perda macro por estudante: {clones['improved']} melhoraram, "
            f"{clones['worsened']} pioraram e {clones['tied']} empataram.",
            "Os intervalos sao nominais e pareados por estudante. "
            "As mudancas temporais descrevem trajetorias observadas.",
            "",
            "## Horizontes",
            "",
            "H=3, 5, 10, H(P) e controle fixo H=9. O alvo e a taxa futura por janela.",
            "",
            "| Regra | Horizonte | Janelas completas |",
            "| --- | --- | ---: |",
        ]
    )
    for rule, label in (
        ("SESSION_INDEX_PARTIAL_ORDER_V1", "Refinada"),
        ("ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1", "Conservadora"),
    ):
        for h in ("H3", "H5", "H10", "budget", "adaptive"):
            value = horizon["rules"][rule][h]
            rows.append(f"| {label} | {h} | {value['complete']['n']} |")
    rows.extend(
        [
            "",
            "## Atribuicao externa",
            "",
            "G6.6: 1.342 padroes aceitos, um em quarentena, 55 lotes e US$ 0 em API.",
            "Modelo Claude Haiku 5.5 informado pelo pesquisador via assinatura. "
            "O ledger nao comprova de forma independente o identificador de modelo.",
            "Foram relatadas duas frases adicionais de briefing a partir de v0025 "
            "e cinco regravacoes de arquivo na mesma execucao.",
            "Os seis canarios registraram concordancia ABSTAIN 1,0; "
            "esse suporte ficou abaixo de dez padroes do limiar de parada.",
            "",
            "## Auditoria",
            "",
            "A auditoria inclui recomputação escalar, reconciliação dos diários e parecer "
            "independente. A amostra de dez estudantes fica no workspace restrito. "
            "O ZIP registra hashes e scripts locais de verificacao.",
            "",
        ]
    )
    (run / "reserved_report_ptbr.md").write_text("\n".join(rows), encoding="utf-8")

    figure: list[dict[str, Any]] = [
        {
            "title": "Adaptação online no teste reservado",
            "labels": ["Global", "Depois de 20 dias", "Mudanca pareada pos menos pre"],
            "series": {
                "Reducao de Log Loss": [overall["micro"][0], late["micro"][0], change["micro"][0]]
            },
            "intervals": [
                overall["nominal_95"]["micro"][0],
                late["nominal_95"]["micro"][0],
                change["micro_nominal_95"][0],
            ],
            "format": ".6",
            "note": "IC95% nominal pareado por estudante",
        }
    ]
    figure.extend(
        [
            {
                "title": "Log Loss no teste reservado",
                "labels": list(main["arms"]),
                "series": {"Log Loss micro": [x["micro"][0] for x in main["arms"].values()]},
                "format": ".6",
                "note": f"{main['n']} alvos comuns",
            },
            {
                "title": "Ablação por extensão do histórico",
                "labels": ["DROP_A", "DROP_E", "DROP_V", "DROP_T"],
                "series": {
                    f"{mode} · {h}": [
                        d["history"][h]["contrasts"][f"{arm}_{mode}"]["micro"][0]
                        for arm in ("DROP_A", "DROP_E", "DROP_V", "DROP_T")
                    ]
                    for mode, h in (("frozen", "1-19"), ("frozen", "20+"), ("online", "1-19"))
                },
                "format": ".6",
                "note": "DROP menos FULL. Consulte a tabela para online em 20+.",
            },
            {
                "title": "Distribuição do benefício individual de FULL",
                "labels": ["mínimo", "p5", "p25", "mediana", "p75", "p95", "máximo"],
                "series": {"LL macro congelada menos online": clones["quantiles"]},
                "format": ".6",
                "note": f"{clones['students']} estudantes com alvo",
            },
        ]
    )
    html = HTML.replace("P na validação", "P no teste reservado").replace(
        "519 estudantes", "259 estudantes"
    )
    (run / "reserved_figures.html").write_text(
        html.replace("__DATA__", json.dumps(figure, ensure_ascii=False)), encoding="utf-8"
    )


def main(run: Path) -> None:
    if read(run / "reserved_qa.json")["status"] != "PASS":
        raise ValueError("Reserved QA must pass")
    report(run)
    evidence = (
        "approval.json",
        "external_approval.json",
        "pt3_freeze.json",
        "pt3_freeze.sha256",
        "pt4_final_inventory.json",
        "g66_external_closure.json",
        "g66_inventory.json",
        "g66_preparation.json",
        "g66_ingestion_055.json",
        "a1_ingestion_3.json",
        "online_validation.json",
        "online_independent_qa.json",
        "ablation_manifest.json",
        "reserved_metrics.json",
        "reserved_longitudinal.json",
        "reserved_qa.json",
        "final_integrity.json",
        "reserved_consulting_report.md",
        "reserved_report_ptbr.md",
        "reserved_figures.html",
    )
    files = {f"evidence/{name}": run / name for name in evidence}
    for name in (
        "p_reserved_prepare.py",
        "p_reserved_evaluate.py",
        "p_longitudinal.py",
        "p_reserved_qa.py",
        "p_reserved_final_bundle.py",
        "p_clone_replay.py",
        "p_experimental.py",
        "p_integrity.py",
        "p_online_validation.py",
        "p_science.py",
        "p_train.py",
    ):
        files[f"code/{name}"] = ROOT / "scripts" / name
    for name in ("A_ONLY", "DROP_A", "DROP_E", "DROP_V", "DROP_T"):
        files[f"checkpoints/{name}.json"] = run / f"{name}.json"
    files["checkpoints/FULL.json"] = ROOT / "runs/p-m2m3-final-v1/model.json"
    files["protocol/reproduction.md"] = ROOT / "docs/p_reserved_test_ptbr.md"
    files["protocol/uv.lock"] = ROOT / "uv.lock"
    for log in run.glob("final_*.log"):
        files[f"checks/{log.name}"] = log
    inventory = run / "reserved_audit_inventory.json"
    digests = {key: sha(value) for key, value in sorted(files.items())}
    local = {
        name: sha(run / name)
        for name in (
            "reserved_predictions.npz",
            "reserved_horizon_evidence.npz",
            "reserved_sample_index.json",
            "reserved_clone_statistics.json",
            "reserved_student_subject_sufficient_statistics.json",
        )
    }
    dump(
        inventory,
        {
            "access": "RESTRICTED_LOCAL",
            "members": digests,
            "restricted_evidence_sha256": local,
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "pt3_sha256": sha(run / "pt3_freeze.json"),
        },
    )
    bundle = run / "P_EXPERIMENTAL_TEST_AUDIT_BUNDLE.zip"
    with ZipFile(bundle, "x", ZIP_DEFLATED) as archive:
        for name, source in sorted(files.items()):
            archive.write(source, name)
        archive.write(inventory, "inventory.json")
    with ZipFile(bundle) as archive:
        assert archive.testzip() is None
        for name, digest in digests.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    checksum = sha(bundle)
    bundle.with_suffix(".zip.sha256").write_text(f"{checksum}  {bundle.name}\n", encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
