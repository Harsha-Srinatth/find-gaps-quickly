"""Takes payment for a cart."""

import datetime

from .cart import Cart


def pay(cart: Cart):
    today = datetime.date.today()
    return f"Paid {cart.total()} on {today}"
