"""Keeps the items a customer wants to buy."""


class Cart:
    def __init__(self):
        self.prices = {}

    def add(self, item, price):
        self.prices[item] = price

    def total(self):
        return sum(self.prices.values())
