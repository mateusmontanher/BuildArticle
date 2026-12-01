"""FSE pin of the frozen P adapter's attribution version (task B1.4, finding F6).

The frozen ``PAdapter`` defaults to ``attribution_version="lp1"``
(``src/buildarticle/longitudinal/adapters/p_adapter.py:209-210`` and ``:373``). LP2 pinned
``"target-only-v2"`` (``scripts/lp2_freeze.py:148``). The FSE uses only that pin:

* :func:`build_fse_p_adapter` passes ``attribution_version="target-only-v2"`` explicitly. It has no
  attribution argument, so no caller can choose another value through it.
* :func:`require_fse_p_attribution` refuses any adapter whose attribution is not the pin. Use it
  on any adapter that was built elsewhere (for example, with the frozen default).

The frozen module is imported read-only and is never monkeypatched.
"""

from __future__ import annotations

from typing import Final

from buildarticle.longitudinal.adapters.p_adapter import FrozenModel, PAdapter

FSE_P_ATTRIBUTION_VERSION: Final = "target-only-v2"


class AttributionPinError(ValueError):
    """The P adapter does not carry the FSE attribution pin."""


def require_fse_p_attribution(adapter: object) -> None:
    """Raise :class:`AttributionPinError` unless ``adapter`` carries the FSE attribution pin."""
    value = getattr(adapter, "attribution_version", None)
    if value != FSE_P_ATTRIBUTION_VERSION:
        raise AttributionPinError(
            f"P attribution must be {FSE_P_ATTRIBUTION_VERSION!r}, not {value!r}"
        )


def build_fse_p_adapter(
    model: FrozenModel | None = None, *, measure_memory: bool = True
) -> PAdapter:
    """The frozen P adapter with the FSE attribution pin passed explicitly."""
    adapter = PAdapter(
        model,
        measure_memory=measure_memory,
        attribution_version=FSE_P_ATTRIBUTION_VERSION,
    )
    require_fse_p_attribution(adapter)
    return adapter
