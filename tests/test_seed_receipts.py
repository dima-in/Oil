from decimal import Decimal
import pytest
from crm import CrmError, purchase_cost


def test_delivery_in_lot_cost():
    assert purchase_cost(dict(kg='12,5', goods='1800', delivery='250'))[-1] == Decimal('164.00')


@pytest.mark.parametrize('changes', [dict(kg=0), dict(delivery=-1), dict(goods='NaN'), dict(kg='.0001')])
def test_reject_invalid_purchase(changes):
    with pytest.raises(CrmError):
        purchase_cost(dict(dict(kg=10, goods=100, delivery=0), **changes))
