"""
===============================================================================
ПРИМЕР 07_TrackingLine.py — чтение трёх инфракрасных датчиков линии
===============================================================================
ЧТО ДЕЛАТЬ:
    Каждые 0.3 с печатает состояние датчиков (0/1) — удобно для проверки
    порогов и распиновки перед настройкой режима 'trackLine'.

АППАРАТНАЯ ЧАСТЬ (BCM):
    левый -> GPIO22, средний -> GPIO27, правый -> GPIO17.

ФУНКЦИЯ:
    run() — читает .value у трёх InputDevice и печатает строку.

ВНИМАНИЕ: в этом примере объекты созданы с "перекрёстными" именами:
    left  = InputDevice(line_pin_right=17)
    right = InputDevice(line_pin_left=22)
    Т.е. переменная left читает ПРАВЫЙ датчик и наоборот. В Server/functions.py
    соответствие прямое (left=22, right=17) — учитывайте при отладке.

ЗАПУСК:  sudo python3 07_TrackingLine.py    (Ctrl+C для выхода)
===============================================================================
"""
import time
import argparse
from gpiozero import InputDevice

line_pin_left = 22
line_pin_middle = 27
line_pin_right = 17

left = InputDevice(pin=line_pin_right)
middle = InputDevice(pin=line_pin_middle)
right = InputDevice(pin=line_pin_left)

def run():
    status_right = right.value
    status_middle = middle.value
    status_left = left.value
    print('left: %d   middle: %d   right: %d' %(status_right,status_middle,status_left))


if __name__ == '__main__':
    try:
      while 1:
        run()
        time.sleep(0.3)
    except KeyboardInterrupt:
        pass


