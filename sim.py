# =============================================================================
# TOOL LIBRARY LOCKER SIMULATION - web version (runs in the browser via Pyodide)
# =============================================================================
# Same model as tool_library_sim.py, rewritten without pandas/numpy so the
# page loads quickly. The web page sends the slider values in, this code runs
# the simulation, and sends the results back as JSON for the page to draw.
#
# In plain English:
#   - Each tool type has one or more identical copies, one per locker.
#   - People ask for a tool at random times. If any copy is in a locker, they
#     take it, pay, and keep it for a random number of days (ACCEPTED).
#   - If every copy is out on loan, they go away (DECLINED, lost demand).
#   - Each use saves some CO2e (e.g. versus everyone buying their own tool),
#     and each copy carries embodied CO2e from being made. Each day of use
#     wears the tool towards the end of its lifespan.
#   - We run the period many times ("repeats") and report the average and a
#     95% confidence range.
# =============================================================================

import json
import math
import random
import statistics
import simpy


# -----------------------------------------------------------------------------
# SECTION 1: LOAN LENGTH
# -----------------------------------------------------------------------------
# A gamma curve: most loans are short, a few are long.
# The page gives us the MOST COMMON loan length (the peak) and the AVERAGE.
# For a gamma curve: peak = (shape - 1) x scale, average = shape x scale.
# So: scale = average - peak, shape = average / scale.

def gamma_params(peak, average):
    scale = average - peak
    shape = average / scale
    return shape, scale


def loan_length(rng, p):
    days = rng.gammavariate(p["shape"], p["scale"])
    return min(max(days, p["min_loan"]), p["max_loan"])


# -----------------------------------------------------------------------------
# SECTION 2: ONE TOOL TYPE OVER THE PERIOD
# -----------------------------------------------------------------------------
# The lockers for one tool type are a SimPy Resource with as many spaces as
# copies stocked. A copy on loan uses one space.

def borrower(env, lockers, stats, price, rng, p):
    if lockers.count < lockers.capacity:      # at least one copy available
        with lockers.request() as req:
            yield req
            stats["accepted"] += 1
            stats["revenue"] += price
            days = loan_length(rng, p)
            stats["days_on_loan"] += days
            yield env.timeout(days)           # copy is out for 'days' days
    else:                                     # every copy is out
        stats["declined"] += 1


def request_generator(env, lockers, stats, rate_per_day, price, rng, p):
    # Random, independent arrivals (a Poisson process)
    while True:
        yield env.timeout(rng.expovariate(rate_per_day))
        env.process(borrower(env, lockers, stats, price, rng, p))


# -----------------------------------------------------------------------------
# SECTION 3: ONE RUN OF THE WHOLE LIBRARY
# -----------------------------------------------------------------------------
# Each tool gets its own random-number stream, seeded from (seed, repeat,
# tool id). Changing one tool's settings therefore doesn't reshuffle the
# randomness for the others, which makes comparisons between settings fairer.

def run_once(tools, p, rep):
    env = simpy.Environment()
    results = {}
    for t in tools:
        stats = {"accepted": 0, "declined": 0, "revenue": 0.0,
                 "days_on_loan": 0.0}
        results[t["id"]] = stats
        rate = t["req_week"] / 7.0 * p["demand_mult"]    # per week -> per day
        if t["lockers"] <= 0 or rate <= 0:
            continue                                     # tool not in use
        rng = random.Random(f"{p['seed']}-{rep}-{t['id']}")
        lockers = simpy.Resource(env, capacity=int(t["lockers"]))
        price = t["price"] * p["price_mult"]
        env.process(request_generator(env, lockers, stats, rate, price, rng, p))
    env.run(until=p["days"])
    return results


# -----------------------------------------------------------------------------
# SECTION 4: STATISTICS HELPERS
# -----------------------------------------------------------------------------

def ci95(values):
    # Average and the 95% "give or take" amount
    m = statistics.fmean(values)
    if len(values) < 2:
        return m, float("nan")
    return m, 1.96 * statistics.stdev(values) / math.sqrt(len(values))


def prepare(params):
    # Turn the page's slider values into what the model uses
    p = dict(params)
    p["shape"], p["scale"] = gamma_params(p["loan_peak"], p["loan_mean"])
    p.setdefault("min_loan", 0.25)
    return p


def costs(tools, p):
    fixed = p["fixed_cost"] * p["days"] / 365.0
    purchase = (sum(t["cost"] * max(int(t["lockers"]), 0) for t in tools)
                if p["include_purchase"] else 0.0)
    return fixed, purchase


def simulate(tools, p, repeats, progress=None):
    # Runs all repeats; returns per-repeat results
    reps = []
    for r in range(1, repeats + 1):
        reps.append(run_once(tools, p, r))
        if progress is not None and (r % 5 == 0 or r == repeats):
            progress(r, repeats)
    return reps


# -----------------------------------------------------------------------------
# SECTION 5: MAIN RUN - called by the page's "Run simulation" button
# -----------------------------------------------------------------------------

def run_model(params_json, progress=None):
    params = json.loads(params_json)
    p = prepare(params)
    tools = params["tools"]
    n = int(p["repeats"])
    reps = simulate(tools, p, n, progress)
    fixed, purchase = costs(tools, p)

    # ---- Carbon: what's embodied in the stock, what each use saves
    def stocked(t):
        return max(int(t["lockers"]), 0)
    embodied = sum(t.get("embodied", 0) * stocked(t) for t in tools)

    # ---- System totals per repeat
    tot = {k: [sum(rr[t["id"]][k] for t in tools) for rr in reps]
           for k in ("accepted", "declined", "revenue", "days_on_loan")}
    tot["profit"] = [v - fixed - purchase for v in tot["revenue"]]
    tot["co2_saved"] = [sum(rr[t["id"]]["accepted"] * t.get("co2_use", 0)
                            for t in tools) for rr in reps]
    tot["co2_net"] = [v - embodied for v in tot["co2_saved"]]
    totals = {k: ci95(v) for k, v in tot.items()}

    # ---- Per tool averages
    per_tool = []
    for t in tools:
        acc = [rr[t["id"]]["accepted"] for rr in reps]
        dec = [rr[t["id"]]["declined"] for rr in reps]
        rev = [rr[t["id"]]["revenue"] for rr in reps]
        out = [rr[t["id"]]["days_on_loan"] for rr in reps]
        a, d = statistics.fmean(acc), statistics.fmean(dec)
        days_used = statistics.fmean(out)
        lockers = stocked(t)
        life = t.get("life_days", 0)
        per_tool.append({
            "id": t["id"], "title": t["title"], "lockers": lockers,
            "accepted": a, "declined": d, "revenue": statistics.fmean(rev),
            "days_used": days_used,
            "declined_pct": 100 * d / (a + d) if a + d else 0.0,
            "util_pct": (100 * days_used / (p["days"] * lockers)
                         if lockers else 0.0),
            # Wear: average days of use per copy, as a % of its lifespan.
            # Over 100% means each copy would have needed replacing.
            "wear_pct": (100 * days_used / lockers / life
                         if lockers and life > 0 else None),
            "co2_saved": a * t.get("co2_use", 0),
            "embodied": t.get("embodied", 0) * lockers,
        })

    # ---- Repeats check: precision of every output vs the target
    outputs = {"Total uses": tot["accepted"],
               "Total declined": tot["declined"],
               "Total days of use": tot["days_on_loan"],
               "Total revenue": tot["revenue"],
               "Total CO2e saved": tot["co2_saved"]}
    names = {"accepted": "uses", "declined": "declined", "revenue": "revenue"}
    for t in tools:
        if int(t["lockers"]) <= 0:
            continue
        for k in ("accepted", "declined", "revenue"):
            outputs[f"{t['title']} {names[k]}"] = [rr[t["id"]][k] for rr in reps]
    check, worst = [], 0
    target = p["target"]
    for name, vals in outputs.items():
        m, h = ci95(vals)
        if m == 0 or math.isnan(h):
            continue
        prec = h / m
        need = math.ceil(n * (prec / target) ** 2)
        worst = max(worst, need)
        check.append({"output": name, "precision_pct": 100 * prec,
                      "needed": need, "ok": need <= n})

    # ---- Convergence: running average of revenue and its 95% range
    rev = tot["revenue"]
    conv = {"n": [], "mean": [], "lo": [], "hi": []}
    for i in range(2, n + 1):
        m, h = ci95(rev[:i])
        conv["n"].append(i); conv["mean"].append(m)
        conv["lo"].append(m - h); conv["hi"].append(m + h)

    return json.dumps({
        "totals": totals, "fixed_cost": fixed, "purchase_cost": purchase,
        "embodied": embodied,
        "per_tool": per_tool, "check": check, "worst_needed": worst,
        "repeats": n, "convergence": conv,
    })


# -----------------------------------------------------------------------------
# SECTION 6: SENSITIVITY - called by the page's "Sensitivity" button
# -----------------------------------------------------------------------------
# Nudges each factor down and up by the same percentage (e.g. 20%), one at a
# time, keeping everything else at the current slider values, and records
# the average profit each time. The factors that move profit most are the
# ones the model is most sensitive to. All runs use the same random seeds,
# so the differences come from the factor, not from luck.

FACTORS = [
    ("Demand (all tools)", "demand_mult"),
    ("Price per use (all tools)", "price_mult"),
    ("Average loan length", "loan_mean"),
    ("Most common loan length", "loan_peak"),
    ("Maximum loan length", "max_loan"),
    ("Fixed running cost", "fixed_cost"),
]


def mean_profit(tools, params, repeats):
    p = prepare(params)
    reps = simulate(tools, p, repeats)
    fixed, purchase = costs(tools, p)
    rev = [sum(rr[t["id"]]["revenue"] for t in tools) for rr in reps]
    return statistics.fmean(rev) - fixed - purchase


def run_sensitivity(params_json, progress=None):
    params = json.loads(params_json)
    tools = params["tools"]
    pct = params["sens_pct"] / 100.0
    repeats = int(params["sens_repeats"])
    total_runs = 1 + 2 * len(FACTORS)
    done = 0

    base = mean_profit(tools, params, repeats)
    done += 1
    if progress is not None:
        progress(done, total_runs)

    rows = []
    for label, key in FACTORS:
        res = {}
        for side, mult in (("low", 1 - pct), ("high", 1 + pct)):
            q = dict(params)
            q[key] = params[key] * mult
            # Keep the loan curve valid: the peak must stay below the average
            if q["loan_peak"] >= q["loan_mean"] - 0.05:
                if key == "loan_peak":
                    q["loan_peak"] = q["loan_mean"] - 0.05
                else:
                    q["loan_mean"] = q["loan_peak"] + 0.05
            res[side] = mean_profit(tools, q, repeats) - base
            done += 1
            if progress is not None:
                progress(done, total_runs)
        rows.append({"factor": label, "low": res["low"], "high": res["high"],
                     "swing": abs(res["high"] - res["low"])})

    rows.sort(key=lambda r: r["swing"], reverse=True)
    return json.dumps({"base_profit": base, "pct": params["sens_pct"],
                       "repeats": repeats, "rows": rows})
