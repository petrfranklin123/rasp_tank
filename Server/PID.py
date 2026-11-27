#! /usr/bin/python
# File name   : car_dir.py
# Description : By controlling Servo,thecamera can move Up and down,left and right and the Ultrasonic wave can move to left and right.
# Website     : www.gewbot.com
# Author      : William
# Date        : 2018/08/22
"""
===============================================================================
МОДУЛЬ PID.py — классический ПИД-регулятор
===============================================================================
НАЗНАЧЕНИЕ:
    Универсальный пропорционально-интегрально-дифференциальный регулятор.
    В проекте импортируется в camera_opencv.py и FPV.py, где создаётся
    объект pid с коэффициентами Kp=0.5, Ki=0, Kd=0. Однако фактическое
    слежение за объектом там реализовано вручную (servoMove), поэтому
    регулятор сейчас фактически не участвует в управлении — это задел
    для более корректной реализации слежения.

МАТЕМАТИКА:
    выход = Kp*error + Ki*сумма(error*dt) + Kd*(de/dt)
    где dt — время между вызовами GenOut (вычисляется автоматически).

ИНТЕРФЕЙС:
    PID()                  — создать регулятор (все коэффициенты 0)
    SetKp/SetKi/SetKd(v)   — задать коэффициенты
    SetPrevError(e)        — вручную задать предыдущую ошибку
    Initialize()           — сбросить накопленное состояние и таймеры
    GenOut(error) -> float — вычислить управляющее воздействие

ПРИМЕЧАНИЕ:
    Класс НЕ ограничивает выход (нет anti-windup) — при больших ошибках
    интегральная часть может накапливаться неограниченно. При доработках
    робота это стоит учесть.
===============================================================================
"""
import time


class PID:
    def __init__(self):
        """Создаёт регулятор с нулевыми коэффициентами и обнулённым состоянием."""
        self.Kp = 0
        self.Kd = 0
        self.Ki = 0
        self.Initialize()

    def SetKp(self,invar):
        """Задаёт пропорциональный коэффициент Kp.

        Вход: invar — число (например 0.5).
        Выход: нет.
        """
        self.Kp = invar

    def SetKi(self,invar):
        """Задаёт интегральный коэффициент Ki.

        Вход: invar — число.  Выход: нет.
        """
        self.Ki = invar

    def SetKd(self,invar):
        """Задаёт дифференциальный коэффициент Kd.

        Вход: invar — число.  Выход: нет.
        """
        self.Kd = invar

    def SetPrevError(self,preverror):
        """Задаёт "предыдущую ошибку" для корректного расчёта D-составляющей
        при первом вызове GenOut.

        Вход: preverror — число.  Выход: нет.
        """
        self.prev_error = preverror

    def Initialize(self):
        """Сбрасывает таймеры и накопленные суммы (интеграл, ошибки).

        Вход:  нет.  Выход: нет.
        """
        self.currtime = time.time()
        self.prevtime = self.currtime

        self.prev_error = 0

        self.Cp = 0
        self.Ci = 0
        self.Cd = 0

    def GenOut(self,error):
        """Вычисляет управляющее воздействие по текущей ошибке.

        Вход:
          error — рассогласование (например, желаемая_позиция - текущая).
        Выход:
          float — сумма P-, I- и D-составляющих.

        Внутри:
          dt  = время с предыдущего вызова;
          de  = изменение ошибки;
          Cp  = Kp*error;
          Ci += error*dt   (накопленный интеграл);
          Cd  = de/dt (если dt>0, иначе 0 — защита от деления на ноль).
        """
        self.currtime = time.time()
        dt = self.currtime - self.prevtime
        de = error - self.prev_error

        self.Cp = self.Kp*error
        self.Ci += error*dt

        self.Cd = 0
        if dt > 0:
            self.Cd = de/dt

        self.prevtime = self.currtime
        self.prev_error = error

        return self.Cp + (self.Ki*self.Ci) + (self.Kd*self.Cd)
