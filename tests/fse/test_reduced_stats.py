import pytest

from buildarticle.fse import contracts as c
from buildarticle.fse.stats import paired, reduced


def test_active_milestones_and_four_cell_block_plan():
    assert reduced.primary_milestone().milestone == 100
    assert {(x.milestone, x.block) for x in reduced.milestone_specs()} == {
        (50, None),
        (100, None),
        (None, (1, 50)),
        (None, (51, 100)),
    }
    plan = paired.make_bootstrap_plan({cell: 2 for cell in c.ACTIVE_CELLS}, replicates=20)
    assert set(plan.cells) == {"A1", "A2", "D1", "D2"}
    assert len(set(plan.draws)) == 1


def test_primary_rejects_nonactive_plan():
    plan = paired.make_bootstrap_plan({cell: 2 for cell in c.CELLS}, replicates=2)
    with pytest.raises(ValueError, match="four cells"):
        reduced.primary_contrasts({}, plan, {}, axis="calendar_days", milestone="100")


def test_active_macro_rejects_excluded_and_incomplete_design():
    from buildarticle.fse.stats.aggregate import TrajectoryAggregate

    rows = {
        f"{cell}-R{r}": TrajectoryAggregate(f"{cell}-R{r}", cell, r, 1, 1, 0.5, 1)
        for cell in c.ACTIVE_CELLS
        for r in c.ACTIVE_REPLICAS
    }
    assert reduced.macro_micro(rows).complete
    rows["E1-R1"] = TrajectoryAggregate("E1-R1", "E1", 1, 1, 1, 0.5, 1)
    with pytest.raises(ValueError, match="eight"):
        reduced.macro_micro(rows)
    del rows["E1-R1"]
    del rows["A1-R1"]
    with pytest.raises(ValueError, match="eight"):
        reduced.macro_micro(rows)


def test_primary_rejects_replacement_replica():
    plan = paired.make_bootstrap_plan({cell: 2 for cell in c.ACTIVE_CELLS}, replicates=2)
    members = {cell: [f"{cell}-R2", f"{cell}-R3"] for cell in c.ACTIVE_CELLS}
    with pytest.raises(ValueError, match="replicas 1 and 2"):
        reduced.primary_contrasts({}, plan, members, axis="calendar_days", milestone="100")
