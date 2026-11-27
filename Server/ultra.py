#!/usr/bin/python3
# File name   : Ultrasonic.py
# Description : Detection distance and tracking with ultrasonic
# Website     : www.adeept.com

"""
===============================================================================
МОДУЛЬ ultra.py — ультразвуковой дальномер HC-SR04
===============================================================================
НАЗНАЧЕНИЕ:
    Измеряет расстояние до препятствия. Используется функциями
    "автопилот" (functions.automaticProcessing) и "держать дистанцию"
    (functions.keepDisProcessing).

АППАРАТНАЯ ЧАСТЬ (нумерация BCM):
    Tr (trigger) -> GPIO23   — импульс запуска измерения
    Ec (echo)    -> GPIO24   — приём отражённого импульса
    Максимальная измеряемая дистанция: 2 м (параметр max_distance=2).

ЭКСПОРТ:
    checkdist() -> расстояние в сантиметрах (float).

ПРИМЕЧАНИЕ:
    Объект DistanceSensor создаётся на уровне модуля, поэтому при импорте
    модуля сразу занимаются GPIO23/24. Импортировать ultra.py можно
    только один раз в процессе (повторный импорт из другого модуля
    вернёт уже созданный объект из кэша sys.modules).
===============================================================================
"""

from gpiozero import DistanceSensor
from time import sleep

Tr = 23
Ec = 24
sensor = DistanceSensor(echo=Ec, trigger=Tr,max_distance=2) # Maximum detection distance 2m.

def checkdist():
    """Возвращает текущее расстояние до препятствия.

    Вход:  нет.
    Выход: float — расстояние в сантиметрах.
           sensor.distance даёт долю от max_distance (0.0..1.0),
           поэтому результат умножается на 100 (2 м -> 200 см).
           Если эхо не вернулось, gpiozero возвращает максимальное значение
           (обычно ~200 см).
    """
    return (sensor.distance) *100 # Unit: cm

if __name__ == "__main__":
    # Самопроверка: печатаем расстояние каждые 50 мс.
    while True:
        distance = checkdist() 
        print("%.2f cm" %distance)
        sleep(0.05)
