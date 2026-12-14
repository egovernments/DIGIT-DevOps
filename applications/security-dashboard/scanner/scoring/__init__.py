"""Security scoring, gating, and trend/metric aggregation."""
from .score import weights, score10, security_percent, band, score_obj
from .gates import VERDICTS, service_verdict, compute_gate_passed
from .stats import SEV_LABELS, counts_for, fixable_by, counts_by
from .trends import service_series, sparkline, trend_delta
from .metrics import repo_card, estate_metrics, repo_metrics
from .sla import estate_sla, sla_thresholds
