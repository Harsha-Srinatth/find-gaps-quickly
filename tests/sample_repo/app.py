"""Starts the shop."""

from shop.cart import Cart
from shop.payments import pay


def main():
    cart = Cart()
    cart.add("book", 12)
    print(pay(cart))


if __name__ == "__main__":
    main()
