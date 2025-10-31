"""
algo_trap_simulation.py

Toy simulation of an illiquid option market where an algorithmic market maker
acts as both buyer and seller and "traps" normal buyers as described by the user.

Usage:
    - Save this file and run with: python algo_trap_simulation.py
    - The script writes outputs to the `algo_sim_output/` folder: trades.csv,
      human_positions.csv and price_path.png

This is intentionally a simple, reproducible, well-documented script intended for
educational and demonstration purposes only.

You can copy this file directly to a GitHub repository.

License: MIT (feel free to adapt)
"""

import csv
import random
import os
from dataclasses import dataclass
from typing import List
import matplotlib.pyplot as plt

# ----------------- Configurable parameters -----------------
FAIR_PRICE = 40.0
INITIAL_BID = 20.0
INITIAL_ASK = 80.0
AGGRESSIVE_BID = 22.0        # algo becomes buyer at 22 after human interest
HUMAN_ENTRY_PRICE = 21.0     # human posts initial buy at 21
WIDENED_ASK = 100.0          # algo widens ask while trapping
SELL_TRIGGER_MULTIPLIER = 1.20
SELL_TRIGGER_PRICE = FAIR_PRICE * SELL_TRIGGER_MULTIPLIER  # 48.0
SIM_STEPS = 120
HUMAN_ARRIVAL_STEP = 5
OTHER_HUMAN_STEPS = [40, 70, 100]
ACCUMULATION_QTY_PER_STEP = 1.0
UNIT_QTY = 1.0
OUTPUT_DIR = "algo_sim_output"

# ----------------- Data structures -----------------
@dataclass
class Trade:
    step: int
    side: str        # 'buy' or 'sell' or 'quote_change' etc.
    participant: str
    qty: float
    price: float
    note: str = ""

# ----------------- Simulation state -----------------
orderbook = {"bid": INITIAL_BID, "ask": INITIAL_ASK}
last_trade_price = (INITIAL_BID + INITIAL_ASK) / 2.0
algo_inventory = 0.0
algo_cash = 0.0
trades: List[Trade] = []
human_positions = []  # tuples of (participant, step, qty, price)

random.seed(42)  # deterministic results

# ----------------- Helpers -----------------
def record_trade(step, side, participant, qty, price, note=""):
    trades.append(Trade(step=step, side=side, participant=participant, qty=qty, price=price, note=note))


def execute_buy(step, buyer_label, buy_price, qty=UNIT_QTY):
    """Buyer attempts to buy qty at buy_price.
    If buy_price >= ask -> execute at ask.
    Else -> thin-market fill at buy_price (slippage).
    """
    global last_trade_price, algo_inventory, algo_cash, orderbook
    if buy_price >= orderbook["ask"]:
        exec_price = orderbook["ask"]
        last_trade_price = exec_price
        # If algo was the seller (i.e., offered the ask), reduce algo inventory if possible
        if orderbook["ask"] in (WIDENED_ASK, INITIAL_ASK) and algo_inventory > 0:
            sold_qty = min(qty, algo_inventory)
            algo_inventory -= sold_qty
            algo_cash += sold_qty * exec_price
        record_trade(step, "buy", buyer_label, qty, exec_price, note="hit_ask")
        return exec_price
    else:
        exec_price = buy_price
        last_trade_price = exec_price
        record_trade(step, "buy", buyer_label, qty, exec_price, note="filled_below_ask")
        return exec_price


def execute_sell(step, seller_label, sell_price, qty=UNIT_QTY):
    """Seller attempts to sell qty at sell_price.
    If sell_price <= bid -> execute at bid.
    Else -> thin-market fill at seller price.
    """
    global last_trade_price, algo_inventory, algo_cash, orderbook
    if sell_price <= orderbook["bid"]:
        exec_price = orderbook["bid"]
        last_trade_price = exec_price
        if orderbook["bid"] in (INITIAL_BID, AGGRESSIVE_BID):
            # algo is providing buy liquidity at its bid -> it picks up inventory
            algo_inventory += qty
            algo_cash -= exec_price * qty
        record_trade(step, "sell", seller_label, qty, exec_price, note="hit_bid")
        return exec_price
    else:
        exec_price = sell_price
        last_trade_price = exec_price
        record_trade(step, "sell", seller_label, qty, exec_price, note="sold_above_bid")
        return exec_price

# ----------------- Simulation loop -----------------

def run_simulation():
    global orderbook, last_trade_price, algo_inventory, algo_cash

    price_path = []

    for step in range(SIM_STEPS):
        price_path.append(last_trade_price)

        # 1) human initial entry
        if step == HUMAN_ARRIVAL_STEP:
            p = execute_buy(step, "Human_1", HUMAN_ENTRY_PRICE, qty=1.0)
            human_positions.append(("Human_1", step, 1.0, p))
            orderbook["bid"] = AGGRESSIVE_BID
            orderbook["ask"] = WIDENED_ASK
            record_trade(step, "quote_change", "algo", 0, 0.0, note=f"algo_switched_bid={AGGRESSIVE_BID}_ask={WIDENED_ASK}")

        # 2) algo accumulation while aggressive and price < fair
        if orderbook["bid"] == AGGRESSIVE_BID and last_trade_price < FAIR_PRICE:
            exec_price = execute_sell(step, "ExternalSeller", orderbook["bid"], qty=ACCUMULATION_QTY_PER_STEP)
            record_trade(step, "algo_accumulate", "algo", ACCUMULATION_QTY_PER_STEP, exec_price, note="accumulate")

        # 3) periodic other human buyers that may push price to the trigger
        if step in OTHER_HUMAN_STEPS:
            buy_price = min(SELL_TRIGGER_PRICE, last_trade_price + random.uniform(1.0, 8.0))
            p = execute_buy(step, f"Human_big_{step}", buy_price, qty=1.0)
            human_positions.append((f"Human_big_{step}", step, 1.0, p))

            if buy_price >= SELL_TRIGGER_PRICE and algo_inventory > 0:
                sell_qty = algo_inventory
                # Algo sells inventory at trigger price to the big buyer
                record_trade(step, "sell", "algo", sell_qty, SELL_TRIGGER_PRICE, note="algo_sells_at_trigger")
                # Buyer receives the inventory
                human_positions.append((f"Human_big_{step}_received_algo", step, sell_qty, SELL_TRIGGER_PRICE))
                algo_cash += SELL_TRIGGER_PRICE * sell_qty
                algo_inventory = 0.0
                # Reset quotes back to trap state (bid=20, ask=100)
                orderbook["bid"] = INITIAL_BID
                orderbook["ask"] = WIDENED_ASK
                record_trade(step, "quote_change", "algo", 0, 0.0, note=f"algo_reset_bid={INITIAL_BID}_ask={WIDENED_ASK}")

        # 4) drift when back to initial
        if orderbook["bid"] == INITIAL_BID and orderbook["ask"] == WIDENED_ASK:
            last_trade_price += random.uniform(-1.0, 1.0)
            if last_trade_price < 0.5:
                last_trade_price = 0.5

    # produce outputs
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    trades_csv = os.path.join(OUTPUT_DIR, "trades.csv")
    with open(trades_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["step", "side", "participant", "qty", "price", "note"])
        for tr in trades:
            writer.writerow([tr.step, tr.side, tr.participant, tr.qty, tr.price, tr.note])

    human_csv = os.path.join(OUTPUT_DIR, "human_positions.csv")
    with open(human_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["participant", "step", "qty", "price", "notional", "pnl_vs_fair"])
        for hp in human_positions:
            participant, step, qty, price = hp
            notional = qty * price
            pnl_vs_fair = (FAIR_PRICE - price) * qty
            writer.writerow([participant, step, qty, price, notional, pnl_vs_fair])

    # Plot price path
    plt.figure(figsize=(10, 5))
    plt.plot(range(len(price_path)), price_path, marker='o', label='last_trade_price')
    for (participant, step, qty, price) in human_positions:
        if participant == "Human_1":
            plt.scatter([step], [price], marker='D', s=80)
        if "Human_big_" in participant and 'received_algo' not in participant:
            plt.scatter([step], [price], marker='^', s=60)
        if 'received_algo' in participant:
            plt.scatter([step], [price], marker='s', s=100)

    plt.axhline(FAIR_PRICE, linewidth=1.0, linestyle='--', label='fair_price')
    plt.axhline(SELL_TRIGGER_PRICE, linewidth=1.0, linestyle=':', label='sell_trigger (20% above fair)')
    plt.xlabel("Simulation step")
    plt.ylabel("Price")
    plt.title("Simulated Price Path (toy model)")
    plt.legend(loc='upper right', fontsize='small')
    plt.grid(True)
    plot_file = os.path.join(OUTPUT_DIR, "price_path.png")
    plt.savefig(plot_file, dpi=150)
    plt.close()

    print(f"Saved trades -> {trades_csv}")
    print(f"Saved human positions -> {human_csv}")
    print(f"Saved plot -> {plot_file}")
    print("\nHuman P&L vs fair price:")
    for hp in human_positions:
        participant, step, qty, price = hp
        pnl_vs_fair = (FAIR_PRICE - price) * qty
        print(f"{participant:25s} | step {step:3d} | qty {qty:4.1f} | price {price:6.2f} | pnl_vs_fair {pnl_vs_fair:7.2f}")


if __name__ == "__main__":
    run_simulation()
