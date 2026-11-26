from buildarticle.data.c064.g6.policies import Observation, Policy, State, project


def test_candidate_projections_preserve_unobserved() -> None:
    unobserved = Observation("s", State.UNOBSERVED, False)
    assert project(unobserved, Policy.O_FULL, event_has_errors=True) == 0
    for policy in (Policy.O_EVAL, Policy.ABSTAIN, Policy.PESSIMISTIC, Policy.ABSTAIN_PARTIAL):
        assert project(unobserved, policy, event_has_errors=True) is None


def test_ambiguous_assessability_and_partial() -> None:
    ambiguous = Observation("s", State.AMBIGUOUS, True)
    assert project(ambiguous, Policy.O_EVAL, event_has_errors=True) == 0
    assert project(ambiguous, Policy.PESSIMISTIC, event_has_errors=True) == 1
    assert project(ambiguous, Policy.ABSTAIN, event_has_errors=True) is None
    correct = Observation("s", State.CORRECT_SUPPORTED, True)
    assert project(correct, Policy.ABSTAIN_PARTIAL, event_has_errors=True) is None
    assert project(correct, Policy.ABSTAIN_PARTIAL, event_has_errors=False) == 0


def test_all_candidate_policies_and_observation_states() -> None:
    expected = {
        Policy.O_FULL: (1, 0, 0, 0),
        Policy.O_EVAL: (1, 0, 0, None),
        Policy.ABSTAIN: (1, 0, None, None),
        Policy.PESSIMISTIC: (1, 0, 1, None),
        Policy.ABSTAIN_PARTIAL: (1, None, None, None),
    }
    states = (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED, State.AMBIGUOUS, State.UNOBSERVED)
    for policy, values in expected.items():
        actual = tuple(
            project(
                Observation("s", state, state is not State.UNOBSERVED),
                policy,
                event_has_errors=True,
            )
            for state in states
        )
        assert actual == values
    for policy in (Policy.O_EVAL, Policy.ABSTAIN, Policy.PESSIMISTIC, Policy.ABSTAIN_PARTIAL):
        assert (
            project(Observation("s", State.AMBIGUOUS, False), policy, event_has_errors=True) is None
        )
