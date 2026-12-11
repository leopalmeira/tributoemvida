from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CampaignFinancialSummary:
    campaign_id: int
    goal_cents: int
    confirmed_count: int
    refunded_count: int
    gross_confirmed_cents: int
    refunded_cents: int
    net_base_cents: int
    honoree_share_cents: int
    platform_share_cents: int
    processing_costs_cents: int
    transferred_cents: int
    pending_transfer_cents: int
    percent_achieved: float


def compute_split_95_5(net_base_cents: int) -> tuple[int, int]:
    """
    Compute the institutional split:
    - 95% protected for the honoree
    - 5% for platform maintenance
    Uses integer cents with exact half-up rounding for odd-cent amounts so
    honoree_share + platform_share == net_base_cents.
    """
    if net_base_cents <= 0:
        return 0, 0
    honoree_share = (net_base_cents * 95 + 50) // 100
    platform_share = net_base_cents - honoree_share
    return honoree_share, platform_share


def build_financial_summary(
    *,
    campaign_id: int,
    goal_cents: int,
    confirmed_cents: int,
    confirmed_count: int,
    refunded_cents: int,
    refunded_count: int,
    processing_costs_cents: int,
    transferred_cents: int,
) -> CampaignFinancialSummary:
    gross_confirmed_cents = confirmed_cents + refunded_cents
    net_base_cents = confirmed_cents
    honoree_share_cents, platform_share_cents = compute_split_95_5(net_base_cents)
    pending_transfer_cents = max(0, honoree_share_cents - transferred_cents)
    percent_achieved = round((net_base_cents / goal_cents) * 100.0, 2) if goal_cents > 0 else 0.0
    return CampaignFinancialSummary(
        campaign_id=campaign_id,
        goal_cents=goal_cents,
        confirmed_count=confirmed_count,
        refunded_count=refunded_count,
        gross_confirmed_cents=gross_confirmed_cents,
        refunded_cents=refunded_cents,
        net_base_cents=net_base_cents,
        honoree_share_cents=honoree_share_cents,
        platform_share_cents=platform_share_cents,
        processing_costs_cents=processing_costs_cents,
        transferred_cents=transferred_cents,
        pending_transfer_cents=pending_transfer_cents,
        percent_achieved=percent_achieved,
    )
