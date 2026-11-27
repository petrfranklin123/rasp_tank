#!/usr/bin/env python3
# File name   : initPosServos.py
# Author	  : Adeept
"""
===============================================================================
МОДУЛЬ initPosServos.py — установка ВСЕХ сервоприводов в среднее положение
===============================================================================
НАЗНАЧЕНИЕ:
    Утилита для сборки/наладки: выставляет все 16 каналов PCA9685 в 90°
    (среднее положение) и держит их так, пока процесс не остановят.
    Запускается автоматически при первой загрузке (см. setup.py) — чтобы
    удобно было надеть качалки на сервоприводы.

АППАРАТНАЯ ЧАСТЬ:
    PCA9685 по I2C (адрес 0x5F), частота 50 Гц,
    импульсы 500..2400 мкс, диапазон 180°.

ОТЛИЧИЕ ОТ Server/RPIservo.py:
    Здесь нет потоков и режимов — простой разовый цикл по 16 каналам.

ЗАПУСК:  sudo python3 initPosServos.py    (Ctrl+C для выхода)
===============================================================================
"""

from board import SCL, SDA
import busio
from adafruit_motor import servo
from adafruit_pca9685 import PCA9685
import time

i2c = busio.I2C(SCL, SDA)
pwm_servo = PCA9685(i2c, address=0x5f)  
pwm_servo.frequency = 50  

servo_num = 16

for i in range(servo_num):
    servo_angle = servo.Servo(
        pwm_servo.channels[i], 
        min_pulse=500, 
        max_pulse=2400,
        actuation_range=180
    )
    servo_angle.angle = 90
while True:
    time.sleep(1)
