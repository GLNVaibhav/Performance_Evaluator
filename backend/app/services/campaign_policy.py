from dataclasses import dataclass

from app.schemas.campaign import CampaignConfig


@dataclass(frozen=True)
class Decision:
    highest_pass: int | None
    lowest_fail: int | None
    next_vus: int | None
    reason: str | None


def decide(config: CampaignConfig, observations: list[tuple[int, str | None]]) -> Decision:
    passed = max((vus for vus, verdict in observations if verdict == "PASS"), default=None)
    failed = min((vus for vus, verdict in observations if verdict == "FAIL"), default=None)
    if passed is not None and failed is not None and passed >= failed:
        return Decision(passed, failed, None, "INCONSISTENT_EVIDENCE")
    if any(verdict not in {"PASS", "FAIL"} for _, verdict in observations):
        return Decision(passed, failed, None, "EXECUTION_FAILURE")
    if passed is not None and failed is not None:
        if failed - passed <= config.tolerance:
            return Decision(passed, failed, None, "CONVERGED")
        candidate = (passed + failed + 1) // 2
    elif passed is not None:
        if passed == config.max_vus:
            return Decision(passed, failed, None, "ALL_PASS_CEILING")
        candidate = min(config.max_vus, passed * 2)
    elif failed is not None:
        if failed == config.min_vus:
            return Decision(passed, failed, None, "ALL_FAIL_FLOOR")
        candidate = max(config.min_vus, failed // 2)
    else:
        candidate = config.plan.target_vus
    if len(observations) >= config.max_experiments:
        return Decision(passed, failed, None, "EXPERIMENT_BUDGET")
    tried = {vus for vus, _ in observations}
    if candidate in tried:
        return Decision(passed, failed, None, "NO_UNTESTED_CANDIDATE")
    return Decision(passed, failed, candidate, None)
