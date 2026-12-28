<?php

function dashboardChartDate(string $value): ?DateTimeImmutable
{
    if (!preg_match('/^\d{4}-\d{2}-\d{2}$/', $value)) {
        return null;
    }

    $date = DateTimeImmutable::createFromFormat("!Y-m-d", $value);
    $errors = DateTimeImmutable::getLastErrors();

    if (
        $date === false ||
        ($errors !== false && ($errors["warning_count"] > 0 || $errors["error_count"] > 0)) ||
        $date->format("Y-m-d") !== $value
    ) {
        return null;
    }

    return $date;
}

function resolveDashboardChartRange(array $query): array
{
    $period = $query["period"] ?? "month";

    if (!is_string($period) || !in_array($period, ["today", "week", "month", "custom"], true)) {
        throw new InvalidArgumentException("Invalid chart period.");
    }

    $today = new DateTimeImmutable("today");

    if ($period === "today") {
        $start = $today;
        $endExclusive = $today->modify("+1 day");
    } elseif ($period === "week") {
        $start = $today->modify("monday this week");
        $endExclusive = $today->modify("+1 day");
    } elseif ($period === "month") {
        $start = $today->modify("first day of this month");
        $endExclusive = $today->modify("+1 day");
    } else {
        $startValue = $query["start"] ?? null;
        $endValue = $query["end"] ?? null;

        if (!is_string($startValue) || !is_string($endValue)) {
            throw new InvalidArgumentException("A valid custom date range is required.");
        }

        $start = dashboardChartDate($startValue);
        $end = dashboardChartDate($endValue);

        if ($start === null || $end === null || $start > $end) {
            throw new InvalidArgumentException("Invalid custom date range.");
        }

        $endExclusive = $end->modify("+1 day");
    }

    return [
        "period" => $period,
        "start" => $start,
        "end_exclusive" => $endExclusive
    ];
}

function dashboardChartDays(array $range): array
{
    $days = [];
    $dates = new DatePeriod(
        $range["start"],
        new DateInterval("P1D"),
        $range["end_exclusive"]
    );

    foreach ($dates as $date) {
        $days[] = $date->format("Y-m-d");
    }

    return $days;
}
