"""Seed fold references, a partial carton ticket and the distinct dispatch bins."""
from domain.fixtures import BINS, MARKET, RETURNED, reference_cards
from domain.intake import add_handover, add_mat
from domain.reference_bank import add_reference
from domain.sorting import add_bin


def seed(conn):
    for reference in reference_cards():
        add_reference(conn, reference, seed=True)
    batch = add_handover(conn, MARKET, seed=True)
    for mat in RETURNED:
        add_mat(conn, batch["id"], mat, seed=True)
    for form in BINS:
        add_bin(conn, batch["id"], form, seed=True)
