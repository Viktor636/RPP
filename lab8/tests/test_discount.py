# Тесты: проверяем, что функция final_price считает правильно.
# pytest сам находит все функции, имя которых начинается на test_.
# assert означает "проверь, что это правда". Если неправда, тест упал.

import pytest

# Берём нашу функцию из файла app/discount.py
from app.discount import final_price


def test_1000():
    # Меньше 5000: скидки нет
    assert final_price(1000) == 1000


def test_4999():
    # На рубль меньше порога: скидки всё ещё нет
    assert final_price(4999) == 4999


def test_5000():
    # Ровно порог: скидка 5 %, 5000 - 250 = 4750
    assert final_price(5000) == 4750


def test_zero():
    # Для нуля функция должна выдать ошибку ValueError.
    # match проверяет, что в тексте ошибки есть эти слова.
    with pytest.raises(ValueError, match="больше нуля"):
        final_price(0)


def test_negative():
    # Для отрицательной суммы тоже должна быть ошибка
    with pytest.raises(ValueError, match="больше нуля"):
        final_price(-1)
