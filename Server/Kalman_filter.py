#! /usr/bin/python
# File name   : car_dir.py
# Description : By controlling Servo,thecamera can move Up and down,left and right and the Ultrasonic wave can move to left and right.
# Website     : www.gewbot.com
# Author      : William
# Date        : 2018/08/22
"""
===============================================================================
МОДУЛЬ Kalman_filter.py — простой одномерный фильтр Калмана
===============================================================================
НАЗНАЧЕНИЕ:
    Сглаживает "дрожащие" входные значения (в проекте — координаты X/Y
    объекта на кадре, которые приходят в servoMove() из camera_opencv.py
    и FPV.py), чтобы сервоприводы камеры не дёргались.

МАТЕМАТИКА (1D):
    x_k1_k1  — сглаженная оценка на предыдущем шаге;
    P        — оценка неопределённости (ковариация);
    Q        — шум процесса (насколько "доверяем" модели движения);
    R        — шум измерения (насколько "шумит" датчик);
    Kg       — коэффициент усиления Калмана 0..1;
    выход    — x_k1_k1 + Kg*(Z - предыдущая_оценка).

ПАРАМЕТРЫ КОНСТРУКТОРА:
    Q — шум процесса. Больше Q -> фильтр быстрее реагирует на изменения.
    R — шум измерения. Больше R -> фильтр сильнее сглаживает (медленнее).

ПРИМЕР ИСПОЛЬЗОВАНИЯ В ПРОЕКТЕ:
    kalman_filter_X = Kalman_filter.Kalman_filter(0.01, 0.1)
    smooth = kalman_filter_X.kalman(raw_x)
===============================================================================
"""
import time


class Kalman_filter:
    def __init__(self,Q,R):
        """Создаёт фильтр.

        Вход:
          Q — шум процесса (например 0.01).
          R — шум измерения (например 0.1).
        Выход: объект фильтра с начальными оценками (P=1, x=0).
        """
        self.Q = Q
        self.R = R
        
        self.P_k_k1 = 1
        self.Kg = 0
        self.P_k1_k1 = 1
        self.x_k_k1 = 0
        self.ADC_OLD_Value = 0
        self.Z_k = 0
        self.kalman_adc_old=0
        
    def kalman(self,ADC_Value):
        """Пропускает одно измерение через фильтр.

        Вход:
          ADC_Value — "сырое" измерение (в проекте — координата X или Y).
        Выход:
          float — сглаженное значение.

        Логика:
          * Если новое значение сильно отличается от предыдущей оценки
            (>= 60), оценка резко подтягивается к измерению
            (веса 0.382/0.618) — быстрая реакция на скачок.
          * Иначе берётся предыдущая оценка (движение "плавно").
          * Затем стандартный шаг Калмана: P = P + Q; Kg = P/(P+R);
            x = x + Kg*(Z - x_old); P = (1-Kg)*P.
        """
        self.Z_k = ADC_Value
        
        if (abs(self.kalman_adc_old-ADC_Value)>=60):
            self.x_k1_k1= ADC_Value*0.382 + self.kalman_adc_old*0.618
        else:
            self.x_k1_k1 = self.kalman_adc_old;
    
        self.x_k_k1 = self.x_k1_k1
        self.P_k_k1 = self.P_k1_k1 + self.Q
    
        self.Kg = self.P_k_k1/(self.P_k_k1 + self.R)
    
        kalman_adc = self.x_k_k1 + self.Kg * (self.Z_k - self.kalman_adc_old)
        self.P_k1_k1 = (1 - self.Kg)*self.P_k_k1
        self.P_k_k1 = self.P_k1_k1
    
        self.kalman_adc_old = kalman_adc
        
        return kalman_adc