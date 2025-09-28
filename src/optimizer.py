# src/optimizer.py
from ortools.linear_solver import pywraplp

def optimize_single(
    demands,
    on_hand0,
    hold_cost,
    stockout_pen,
    lead_L,
    moq=0,
    order_multiple=0,
    fixed_order_cost=0.0,
    safety_stock=0.0,
    max_order_per_period=0.0,
    max_ending_inventory=0.0,
    allow_backorders=True,          # if False: forbid B[t] for t >= lead_L
    exogenous_arrivals=None,
    periods=None,
    backorder_cap=None,             # total cap across horizon (optional)
):
    """
    Hybrid policy:
      - Backorders (B[t] >= 0) exist for all t.
      - If allow_backorders is False, enforce B[t] == 0 for t >= lead_L (no shortages once arrivals are possible).
      - Safety stock I[t] >= SS for t >= lead_L.
    Also supports MOQ, order multiples, fixed order cost, and optional caps.
    """
    T = len(demands)
    periods = periods or list(range(T))
    exogenous_arrivals = exogenous_arrivals or [0.0] * T

    solver = pywraplp.Solver.CreateSolver("CBC")
    if not solver:
        raise RuntimeError("OR-Tools CBC solver not available")

    # Decision variables
    I = [solver.NumVar(0, solver.infinity(), f"I_{t}") for t in periods]
    B = [solver.NumVar(0, solver.infinity(), f"B_{t}") for t in periods]  # always present
    Q = [solver.NumVar(0, solver.infinity(), f"Q_{t}") for t in periods]

    use_fixed_costs = fixed_order_cost and fixed_order_cost > 0
    use_multiples   = order_multiple and order_multiple > 0
    use_moq         = moq and moq > 0

    y = [solver.BoolVar(f"y_{t}") for t in periods] if (use_fixed_costs or use_moq) else None
    k = [solver.IntVar(0, solver.infinity(), f"k_{t}") for t in periods] if use_multiples else None

    # Inventory flow with lead time + exogenous arrivals
    for t in periods:
        arrivals_from_orders = Q[t - lead_L] if (t - lead_L) >= 0 else None
        A_t = float(exogenous_arrivals[t]) if t < len(exogenous_arrivals) else 0.0

        lhs = I[t] - B[t]
        rhs = (I[t-1] - B[t-1] if t > 0 else on_hand0) \
              + (arrivals_from_orders if arrivals_from_orders else 0.0) \
              + A_t \
              - demands[t]
        solver.Add(lhs == rhs)

        # Hybrid: forbid backorders once arrivals are possible
        if not allow_backorders and t >= lead_L:
            solver.Add(B[t] == 0)

        # Safety stock only when arrivals are possible
        if safety_stock and safety_stock > 0 and t >= lead_L:
            solver.Add(I[t] >= safety_stock)

    # MOQ ties to order event
    if use_moq:
        for t in periods:
            solver.Add(Q[t] >= moq * (y[t] if y else 1))

    # Multiples
    if use_multiples:
        for t in periods:
            solver.Add(Q[t] == order_multiple * k[t])
            if y:
                M = 10**6
                solver.Add(k[t] <= M * y[t])  # if k>0 -> y=1

    # Fixed order cost: prevent y=1 with Q=0
    if use_fixed_costs:
        M = 10**6
        for t in periods:
            solver.Add(Q[t] <= M * y[t])

    # Operational caps
    if max_order_per_period and max_order_per_period > 0:
        for t in periods:
            solver.Add(Q[t] <= max_order_per_period)
    if max_ending_inventory and max_ending_inventory > 0:
        for t in periods:
            solver.Add(I[t] <= max_ending_inventory)

    # >>> Backorder total cap (place AFTER variables/constraints, BEFORE objective)
    if backorder_cap is not None:
        solver.Add(solver.Sum(B[t] for t in periods) <= float(backorder_cap))

    # Objective: holding + backorder penalty + fixed order costs
    terms = [hold_cost * I[t] for t in periods]
    terms += [stockout_pen * B[t] for t in periods]
    if use_fixed_costs:
        terms += [fixed_order_cost * y[t] for t in periods]
    solver.Minimize(solver.Sum(terms))

    status = solver.Solve()
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return None

    orders = [Q[t].solution_value() for t in periods]
    invs   = [I[t].solution_value() for t in periods]
    backs  = [B[t].solution_value() for t in periods]
    return orders, invs, backs, solver.Objective().Value()
