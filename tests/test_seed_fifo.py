from decimal import Decimal as D

import pytest

from seed_fifo import SeedStockError, allocate


def test_fifo_and_boundary():
    layers = [(1, 'лен', D('2'), D('100')), (2, 'лен', D('8'), D('130'))]
    assert allocate(layers, 2) == [layers[0]]
    picks = allocate(layers, 5)
    assert sum(q*p for _, _, q, p in picks) == 590
    assert [q for _, _, q, _ in picks] == [2, 3]
    with pytest.raises(SeedStockError):
        allocate(layers, 11)
