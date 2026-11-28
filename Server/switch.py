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

    GPIO9 и GPIO11 одновременно являются SPI0-MISO и SPI0-SCLK. Если в
    /boot/firmware/config.txt включён "dtparam=spi=on" (нужен для WS2812
    в robotLight.py), ядро занимает эти пины и lgpio не может их захватить
    (ошибка "xGpioHandleRequest: Invalid argument" / lgpio.error).
    Поэтому создание LED обёрнуто в try/except: недоступный порт просто
    отключается (ledN = None), а сервер продолжает работать.
===============================================================================
"""

import time
from gpiozero import LED

led1 = None
led2 = None
led3 = None

def create_led(pin):
    """Пытается создать LED на указанном GPIO (BCM).

    Вход:  pin — номер пина BCM.
    Выход: объект LED или None, если пин занят (например, драйвером SPI).
    """
    try:
        return LED(pin)
    except Exception as e:
        print(f"switch.py: GPIO{pin} unavailable ({e}), port disabled")
        return None

def switchSetup():
    """Создаёт объекты LED для трёх портов и сохраняет их в глобальные
    переменные led1, led2, led3.

    Вход:  нет.
    Выход: нет (побочный эффект — глобальные led1..led3; для занятых
           пинов там будет None).
    """
    global led1,led2,led3
    led1 = create_led(9)
    led2 = create_led(25)
    led3 = create_led(11)

def switch(port, status):
    """Включает/выключает один порт.

    Вход:
      port   — номер порта: 1, 2 или 3.
      status — 1 = включить (LED.on()), 0 = выключить (LED.off()).
    Выход: нет. При неверном port печатает подсказку в консоль.
           Если LED для порта не создан (пин занят), вызов игнорируется.
    """
    led = {1: led1, 2: led2, 3: led3}.get(port)
    if led is None:
        if port not in (1, 2, 3):
            print('Wrong Command: Example--switch(3, 1)->to switch on port3')
        return

    if status == 1:
        led.on()
    elif status == 0:
        led.off()

def set_all_switch_off():
    """Выключает все три порта сразу.

    Вход:  нет.  Выход: нет.
    Вызывается при старте серверов и при остановке функций.
    """
    switch(1,0)
    switch(2,0)
    switch(3,0)

def switchClose():
    """Закрывает созданные LED и сбрасывает глобальные переменные.

    Вход/выход: нет. Полезно вызывать при остановке сервера, чтобы
    освободить пины до следующего запуска.
    """
    global led1, led2, led3
    for led in (led1, led2, led3):
        if led is not None:
            try:
                led.close()
            except Exception:
                pass
    led1 = led2 = led3 = None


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