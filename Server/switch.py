#!/usr/bin/env/python3
# File name   : switch.py
# Website     : www.Adeept.com


"""
===============================================================================
МОДУЛЬ switch.py — три "световых" выключателя (порты 1..3)
===============================================================================
НАЗНАЧЕНИЕ:
    Управляет тремя светодиодами/реле на GPIO Raspberry Pi.
    Используется кнопками Port 1..3 в клиентах (GUI/Web/APP), а также
    как аварийная индикация при низком заряде батареи (см. Voltage.py).

АППАРАТНАЯ ЧАСТЬ (нумерация BCM):
    порт 1 -> GPIO9
    порт 2 -> GPIO25
    порт 3 -> GPIO11

ВАЖНО:
    switchSetup() обязательно вызывать ДО switch(), иначе led1..led3
    не существуют и будет NameError.
===============================================================================
"""

import time
from gpiozero import LED

def switchSetup():
    """Создаёт объекты LED для трёх портов и сохраняет их в глобальные
    переменные led1, led2, led3.

    Вход:  нет.
    Выход: нет (побочный эффект — глобальные led1..led3).
    """
    global led1,led2,led3
    led1 = LED(9)
    led2 = LED(25)
    led3 = LED(11)

def switch(port, status):
    """Включает/выключает один порт.

    Вход:
      port   — номер порта: 1, 2 или 3.
      status — 1 = включить (LED.on()), 0 = выключить (LED.off()).
    Выход: нет. При неверном port печатает подсказку в консоль.
    """
    if port == 1:
        if status == 1:
            led1.on()
        elif status == 0:
            led1.off()
    elif port == 2:
        if status == 1:
            led2.on()
        elif status == 0:
            led2.off()
    elif port == 3:
        if status == 1:
            led3.on()
        elif status == 0:
            led3.off()
    else:
        print('Wrong Command: Example--switch(3, 1)->to switch on port3')

def set_all_switch_off():
    """Выключает все три порта сразу.

    Вход:  нет.  Выход: нет.
    Вызывается при старте серверов и при остановке функций.
    """
    switch(1,0)
    switch(2,0)
    switch(3,0)


if __name__ == "__main__":
    # Самопроверка: по очереди включаем порты, затем гасим все.
    switchSetup()
    while True:
        switch(1,1)
        time.sleep(1)
        switch(2,1)
        time.sleep(1)
        switch(3,1)
        time.sleep(1)
        set_all_switch_off()
        time.sleep(1)