#!/usr/bin/env/python
# File name   : 01_LED.py
# Website     : www.Adeept.com
# Author      : Devin
# Date        : 2024/03/10
"""
===============================================================================
ПРИМЕР 01_LED.py — проверка трёх портов (светодиодов/реле)
===============================================================================
ЧТО ДЕЛАЕТ:
    По очереди включает порты 1, 2, 3 (с паузой 1 с), затем выключает все.
    Повторяет бесконечно — удобно для проверки пайки и распиновки.

АППАРАТНАЯ ЧАСТЬ (BCM):
    порт 1 -> GPIO9, порт 2 -> GPIO25, порт 3 -> GPIO11.

ФУНКЦИИ:
    switchSetup()            — создать объекты LED (обязательно до switch());
    switch(port, status)     — port 1..3, status 1=вкл, 0=выкл;
    set_all_switch_off()     — выключить все три.

ЗАПУСК:  sudo python3 01_LED.py    (Ctrl+C для выхода)
===============================================================================
"""

import time
from gpiozero import LED

def switchSetup():
    global led1,led2,led3
    led1 = LED(9)
    led2 = LED(25)
    led3 = LED(11)

def switch(port, status):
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
    switch(1,0)
    switch(2,0)
    switch(3,0)


if __name__ == "__main__":
    switchSetup()
    while True:
        switch(1,1)
        print("LED1 on")
        time.sleep(1)
        switch(2,1)
        print("LED2 on")
        time.sleep(1)
        switch(3,1)
        print("LED3 on")
        time.sleep(1)
        set_all_switch_off()
        print("All LED off")
        time.sleep(1)
