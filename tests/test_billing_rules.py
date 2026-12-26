import pytest

import ai_models
import billing
import codegen_store


def test_a_build_cannot_call_the_ai_more_than_its_limit():
    llm = ai_models.budgeted(lambda m: "ok", 2)
    assert llm([]) == "ok" and llm([]) == "ok"
    with pytest.raises(ai_models.BudgetSpent):
        llm([])


def _db(tmp_path):
    import contextlib
    import sqlite3

    @contextlib.contextmanager
    def connect():
        conn = sqlite3.connect(tmp_path / "t.db")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    return connect


def test_three_free_edits_per_model_family_even_after_deletes(tmp_path):
    codegen_store.configure(_db(tmp_path))
    codegen_store.init_tables()
    first = codegen_store.put("u", code="a", prompt="p")
    second = codegen_store.put("u", code="b", prompt="p", parent_id=first)
    third = codegen_store.put("u", code="c", prompt="p", parent_id=second)
    codegen_store.delete("u", second)
    assert [codegen_store.claim_free_edit("u", m, 3)[1] for m in (first, third, third)] == [2, 1, 0]
    assert codegen_store.claim_free_edit("u", third, 3) is None
    codegen_store.release_free_edit("u", first)
    assert codegen_store.claim_free_edit("u", first, 3)[1] == 0


def test_a_returned_payment_takes_back_only_what_is_unspent(tmp_path):
    ledger = billing.Billing(_db(tmp_path))
    ledger.init_schema()
    ledger.grant_topup("u", 2500, "bachs:ch_1")
    ledger.reserve("u", 2000, "job1")
    done = ledger.claw_back("bachs:ch_1", 1.0, "refund.paid:ch_1")
    assert done["removed"] == 500 and done["short"] == 2000 and ledger.balance("u")["total"] == 0
    assert ledger.claw_back("bachs:unknown", 1.0, "x") is None
