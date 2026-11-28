#!/usr/bin/env/python3
"""
===============================================================================
ПРИМЕР 03_Servo.py — проверка одного сервопривода на PCA9685
===============================================================================
ЧТО ДЕЛАЕТ:
    Плавно поворачивает сервопривод указанного канала от 0 до 180 градусов
    и обратно (шаг 1 градус каждые 10 мс), бесконечно.

АППАРАТНАЯ ЧАСТЬ:
    PCA9685 по I2C (адрес 0x5F), частота 50 Гц.
    Импульсы: min_pulse=500 мкс, max_pulse=2400 мкс, диапазон 180 градусов.

ФУНКЦИИ:
    set_angle(ID, angle) — выставить угол каналу ID (0..15);
    test(channel)        — полный проход 0->180->0.

НАСТРОЙКА:
    channel = 0 в блоке __main__ — поменяйте на нужный канал (0..15).
    ВАЖНО: не ставьте угол, выходящий за механические пределы сервопривода.

ЗАПУСК:  sudo python3 03_Servo.py    (Ctrl+C для выхода)
===============================================================================
"""
#  SPDX-FileCopyrightText: 2021 ladyada for Adafruit Industries
# SPDX-License-Identifier: MIT
# Import the PCA9685 module. Available in the bundle and here:
#   https://github.com/adafruit/Adafruit_CircuitPython_PCA9685
# sudo pip3 install adafruit-circuitpython-motor
# sudo pip3 install adafruit-circuitpython-pca9685
import time
from board import SCL, SDA
import busio
from adafruit_motor import servo
from adafruit_pca9685 import PCA9685

i2c = busio.I2C(SCL, SDA)
# Create a simple PCA9685 class instance.
# Драйвер ШИМ для серво/моторов, адрес на шине I2C — 0x5F (у Adafruit по умолчанию 0x40).
pca = PCA9685(i2c, address=0x5f) #default 0x40

# 50 Гц — стандартная частота для аналоговых сервоприводов (период 20 мс).
pca.frequency = 50

def set_angle(ID, angle):
    """Выставляет угол сервоприводу на канале ID.

    Вход:
      ID    — номер канала PCA9685 (0..15);
      angle — угол в градусах (0..180).
    Выход: нет (только ШИМ-сигнал на канале).
    min_pulse/max_pulse — длительности импульса для 0 и 180 градусов (мкс).
    """
    servo_angle = servo.Servo(pca.channels[ID], min_pulse=500, max_pulse=2400,actuation_range=180)
    servo_angle.angle = angle


def test(channel):
    """Плавно прогоняет серво 0->180->0 с шагом 1 градус (10 мс на шаг).

    Вход:  channel — номер канала PCA9685.
    Выход: нет.
    """
    for i in range(180): # The servo turns from 0 to 180 degrees.
        set_angle(channel, i)
        time.sleep(0.01)
    time.sleep(0.5)
    for i in range(180): # The servo turns from 180 to 0 degrees.
        set_angle(channel, 180-i)
        time.sleep(0.01)
    time.sleep(0.5)

def test_init(servo_0, servo_1):
    for i in range(60):
        set_angle(servo_0, 60 + i)
        set_angle(servo_1, 120 - i)
        time.sleep(0.01)
    time.sleep(0.5)
    for i in range(60):
        set_angle(servo_0, 120 - i)
        set_angle(servo_1, 60 + i)
        time.sleep(0.01)
    time.sleep(0.5)


if __name__ == "__main__":
    channel = 0   # канал для теста (0..15)
    while True:
        # test(channel)
        test_init(0, 1)

# Ниже — примеры ручных команд (оставлены для справки, не выполняются):
# servo7.angle = 90
