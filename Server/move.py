#!/usr/bin/env python3
# coding=utf-8
# File name   : move.py
# Description : Control Motor
# Website     : www.adeept.com
"""
===============================================================================
МОДУЛЬ move.py — низкоуровневое управление ходовыми двигателями шасси
===============================================================================
НАЗНАЧЕНИЕ:
    Управляет четырьмя коллекторными двигателями постоянного тока через
    ШИМ-драйвер PCA9685 (I2C, адрес 0x5F). В отличие от RPIservo.py здесь
    двигатели рассматриваются как "моторы" (throttle от -1.0 до +1.0),
    а не как сервоприводы.

АППАРАТНАЯ ЧАСТЬ:
    PCA9685 подключён по I2C (SCL/SDA Raspberry Pi). Каждый двигатель занимает
    ДВА канала драйвера (IN1/IN2), которые образуют H-мост:
        M1: каналы 15/14   M2: каналы 12/13
        M3: каналы 11/10   M4: каналы 8/9
    Частота ШИМ FREQ = 50 Гц.

ЛОГИЧЕСКАЯ МОДЕЛЬ ШАССИ:
    В этом роботе физически используются только M1 и M2 (левая и правая
    стороны). M3/M4 объявлены и инициализируются, но в move()/trackingMove()
    не задействованы — это задел для расширения (например, 4WD или поворот
    "танковым" способом).

ОСОБЕННОСТЬ ЗНАКА direction (важно при доработках!):
    В WebServer.py/APPServer.py команда 'forward' вызывает move(speed, -1, ...),
    а 'backward' — move(speed, 1, ...). То есть фактически direction = -1
    означает "вперёд", а +1 — "назад" (зависит от того, как распаяны моторы).
    Комментарии внутри move() ("direction == 1 -> forward") описывают
    математику функции, а не фактическое направление робота.

ЭКСПОРТИРУЕМЫЕ ФУНКЦИИ:
    setup()                                  — инициализация I2C и моторов
    motorStop()                              — остановить все моторы
    Motor(channel, direction, motor_speed)   — задать скорость одному мотору
    move(speed, direction, turn, radius)     — движение/поворот всего шасси
    trackingMove(speed, direction, turn)     — "мягкий" поворот (одно колесо)
    destroy()                                — остановить моторы и освободить PCA9685
===============================================================================
"""

import time
from board import SCL, SDA
import busio
from adafruit_pca9685 import PCA9685
from adafruit_motor import motor

MOTOR_M1_IN1 =  15      #Define the positive pole of M1
MOTOR_M1_IN2 =  14      #Define the negative pole of M1
MOTOR_M2_IN1 =  12      #Define the positive pole of M2
MOTOR_M2_IN2 =  13      #Define the negative pole of M2
MOTOR_M3_IN1 =  11      #Define the positive pole of M3
MOTOR_M3_IN2 =  10      #Define the negative pole of M3
MOTOR_M4_IN1 =  8       #Define the positive pole of M4
MOTOR_M4_IN2 =  9       #Define the negative pole of M4

M1_Direction   = -1
M2_Direction  = -1

FREQ = 50

def map(x,in_min,in_max,out_min,out_max):
  """Линейно пересчитывает значение x из диапазона [in_min..in_max]
  в диапазон [out_min..out_max].

  Вход:  x — исходное число; in_min/in_max — границы исходного диапазона;
         out_min/out_max — границы целевого диапазона.
  Выход: число с плавающей точкой в целевом диапазоне.
  Пример: map(50, 0, 100, 0, 1.0) -> 0.5 (половина скорости).
  """
  return (x - in_min)/(in_max - in_min) *(out_max - out_min) +out_min


def setup():#Motor initialization
    """Инициализация моторной части.

    Что делает:
      1. Открывает I2C-шину (SCL/SDA).
      2. Создаёт объект PCA9685 по адресу 0x5F и задаёт частоту 50 Гц.
      3. Создаёт 4 объекта DCMotor (motor1..motor4), каждый на паре каналов.
      4. Включает режим SLOW_DECAY (плавное торможение, меньше рывков).

    Вход:  нет (использует константы каналов выше).
    Выход: нет. Побочный эффект — глобальные объекты motor1..motor4 и
           pwm_motor становятся доступны остальным функциям модуля.
    ВАЖНО: setup() нужно вызвать до move()/Motor()/motorStop(), иначе
           возникнет NameError.
    """
    global motor1,motor2,motor3,motor4,pwm_motor,pwm_motor
    i2c = busio.I2C(SCL, SDA)
    # Create a simple PCA9685 class instance.
    pwm_motor = PCA9685(i2c, address=0x5f) #default 0x40

    pwm_motor.frequency = FREQ

    motor1 = motor.DCMotor(pwm_motor.channels[MOTOR_M1_IN1],pwm_motor.channels[MOTOR_M1_IN2] )
    motor1.decay_mode = (motor.SLOW_DECAY)
    motor2 = motor.DCMotor(pwm_motor.channels[MOTOR_M2_IN1],pwm_motor.channels[MOTOR_M2_IN2] )
    motor2.decay_mode = (motor.SLOW_DECAY)
    motor3 = motor.DCMotor(pwm_motor.channels[MOTOR_M3_IN1],pwm_motor.channels[MOTOR_M3_IN2] )
    motor3.decay_mode = (motor.SLOW_DECAY)
    motor4 = motor.DCMotor(pwm_motor.channels[MOTOR_M4_IN1],pwm_motor.channels[MOTOR_M4_IN2] )
    motor4.decay_mode = (motor.SLOW_DECAY)

def motorStop():#Motor stops
    """Аварийная/обычная остановка: выставляет throttle = 0 всем четырём моторам.

    Вход:  нет.
    Выход: нет. Робот останавливается (моторы заторможены, но PCA9685 активен).
    """
    global motor1,motor2,motor3,motor4
    motor1.throttle = 0
    motor2.throttle = 0
    motor3.throttle = 0
    motor4.throttle = 0

def Motor(channel,direction,motor_speed):
  """Управляет ОДНИМ мотором.

  Вход:
    channel      — номер мотора: 1..4 (1=M1, 2=M2, 3=M3, 4=M4).
    direction    — знак вращения: -1 (реверс) или любое другое число (прямо).
    motor_speed  — скорость в процентах 0..100. Значения >100 обрезаются
                   до 100, отрицательные — до 0.

  Выход: нет.
  Внутри: проценты переводятся в throttle 0.0..1.0 (map), при direction == -1
          знак меняется на отрицательный (реверс). Итог пишется в
          motorN.throttle.
  """
  if motor_speed > 100:
    motor_speed = 100
  elif motor_speed < 0:
    motor_speed = 0

  speed = map(motor_speed, 0, 100, 0, 1.0)

  pwm_motor.frequency = FREQ
  if direction == -1:
    speed = -speed
  if channel == 1:
    motor1.throttle = speed
  elif channel == 2:
    motor2.throttle = speed
  elif channel == 3:
    motor3.throttle = speed
  elif channel == 4:
    motor4.throttle = speed

def move(speed, direction, turn, radius=0.6):   # 0 < radius <= 1  
    """Движение всего шасси (два активных колеса: M1 — левое, M2 — правое).

    Вход:
      speed     — скорость 0..100 (0 = полная остановка через motorStop()).
      direction — 1  : вперёд (математически, см. примечание в шапке модуля);
                  -1 : назад.
                  При направлении "назад" параметр turn игнорируется —
                  оба колеса крутятся в одну сторону.
      turn      — режим поворота при движении вперёд:
                  'left'  — левое колесо назад, правое вперёд (разворот на месте);
                  'right' — левое вперёд, правое назад (разворот в другую сторону);
                  'mid' / любое иное — оба колеса вперёд (прямо).
      radius    — зарезервирован для плавных поворотов, в текущей реализации
                  НЕ используется (оставлен для доработок).

    Выход: нет.
    Побочный эффект: изменяет throttle моторов M1/M2.

    Пример (как вызывают серверы):
      move(50, -1, "mid")  — ехать вперёд со скоростью 50%
      move(50,  1, "left") — поворот налево
    """
    #speed:0~100. direction:1. turn: "left", "right", "mid".
    #speed:0~100. direction:-1. turn: "no".
    if speed == 0:
        motorStop() #all motor stop.
    else:
        if direction == 1: 			# forward
            if turn == 'left': 		# left forward
                Motor(1, M1_Direction, speed)
                Motor(2, -M2_Direction, speed)
            elif turn == 'right': 	# right forward
                Motor(1, -M1_Direction, speed)
                Motor(2, M2_Direction, speed)
            else: 					# forward  (mid)
                Motor(1, M1_Direction, speed)
                Motor(2, M2_Direction, speed)
        elif direction == -1: 		# backward
            Motor(1, -M1_Direction, speed)
            Motor(2, -M2_Direction, speed)

def destroy():
    """Корректное завершение работы: останавливает моторы и освобождает PCA9685.

    Вход:  нет.
    Выход: нет. После вызова move()/Motor() работать не будут (pwm_motor.deinit()).
    Вызывается при выходе из WebServer.py/APPServer.py.
    """
    motorStop()
    pwm_motor.deinit()

def trackingMove(speed, direction, turn, radius=0.6):   # 0 < radius <= 1  
    """"Мягкое" движение для слежения за линией: при повороте работает
    только ОДНО колесо (второе получает throttle 0), поэтому робот
    поворачивает плавнее, чем в move().

    Вход:
      speed     — скорость 0..100 (0 = motorStop()).
      direction — 1 : вперёд; -1 : назад (для назад turn игнорируется).
      turn      — 'left'  : едет только левое колесо (M1);
                  'right' : едет только правое колесо (M2);
                  'mid'   : едут оба колеса прямо.
      radius    — не используется (задел на будущее).

    Выход: нет.
    Используется в functions.trackLineProcessing() и camera_opencv.findLineCtrl().
    """
    if speed == 0:
        motorStop() #all motor stop.
    else:
        if direction == 1: 			# forward
            if turn == 'left': 		# left forward
                Motor(1, M1_Direction, speed)
                Motor(2, 0, speed)
            elif turn == 'right': 	# right forward
                Motor(1, 0, speed)
                Motor(2, M2_Direction, speed)
            else: 					# forward  (mid)
                Motor(1, M1_Direction, speed)
                Motor(2, M2_Direction, speed)
        elif direction == -1: 		# backward
            Motor(1, -M1_Direction, speed)
            Motor(2, -M2_Direction, speed)
            

if __name__ == '__main__':
    # Самопроверка модуля: едем назад 3 с, стоп, вперёд 3 с, стоп.
    try:
        speed_set = 20
        setup()
        move(speed_set, -1, 'mid', 0.8)
        time.sleep(3)
        motorStop()
        time.sleep(1)
        move(speed_set, 1, 'mid', 0.8)
        time.sleep(3)
        motorStop()
    except KeyboardInterrupt:
        destroy()

