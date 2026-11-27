"""
===============================================================================
ПРИМЕР 06_Ultrasonic.py — проверка ультразвукового дальномера HC-SR04
===============================================================================
ЧТО ДЕЛАЕТ:
    Каждые 50 мс печатает расстояние до препятствия в сантиметрах.

АППАРАТНАЯ ЧАСТЬ (BCM):
    Tr (trigger) -> GPIO23, Ec (echo) -> GPIO24, максимум 2 м.

ФУНКЦИИ:
    checkdist() -> float, расстояние в см (sensor.distance * 100).

СРАВНЕНИЕ С Server/ultra.py:
    Полностью идентичная логика; в сервере этот же код вынесен в модуль ultra.py.

ЗАПУСК:  sudo python3 06_Ultrasonic.py    (Ctrl+C для выхода)
===============================================================================
"""
from gpiozero import DistanceSensor
from time import sleep

Tr = 23
Ec = 24
sensor = DistanceSensor(echo=Ec, trigger=Tr,max_distance=2) # Maximum detection distance 2m.

# Get the distance of ultrasonic detection.
def checkdist():
    return (sensor.distance) *100 # Unit: cm

if __name__ == "__main__":
    while True:
        distance = checkdist() 
        print("%.2f cm" %distance)
        sleep(0.05)