#!/usr/bin/env/python
# File name   : Voltage.py
# Website     : www.adeept.com
# Author      : Adeept
"""
===============================================================================
МОДУЛЬ Voltage.py — контроль напряжения батареи (АЦП ADS7830)
===============================================================================
НАЗНАЧЕНИЕ:
    Постоянно (в отдельном потоке) читает напряжение батареи через АЦП
    ADS7830, фильтрует его (медиана + отбрасывание выбросов), показывает
    на OLED и при разряде включает звуковую/световую тревогу.

СХЕМА ИЗМЕРЕНИЯ:
    Батарея -> делитель напряжения R15(3 кОм) / R17(1 кОм) -> канал A0 ADS7830.
    DivisionRatio = R17/(R15+R17) = 0.25, т.е. на АЦП приходит 1/4 напряжения.
    Поэтому реальное напряжение = (ADC/255*ADCVref) / DivisionRatio.

ПАРАМЕТРЫ:
    ADCVref          = 4.93  — опорное напряжение АЦП (В).
    full_voltage     = 8.4   — напряжение полностью заряженной батареи (2S Li-ion).
    WarningThreshold = 6.0   — порог тревоги (В). Ниже — включается сигнализация.
    channel          = 0     — номер входа АЦП.
    average_voltage  — глобальная переменная с последним отфильтрованным
                       напряжением (её читают get_battery_percentage() и др.).

ЭКСПОРТ:
    ADS7830                 — драйвер АЦП (analogRead(channel) -> 0..255).
    BatteryLevelMonitor     — поток мониторинга; методы:
        .start()                     — запустить поток (наследуется от Thread);
        .get_battery_percentage()    — заряд в % строкой ('0'..'100');
        .trigger_alarm()             — разовая тревога (звук + порты 1-3).

ВАЖНО ДЛЯ ДОРАБОТОК:
    * Процент НЕ ограничен 0..100: при напряжении ниже 6 В результат
      будет отрицательным, выше 8.4 — больше 100. Стоит ограничивать.
    * Поток работает в бесконечном цикле без возможности остановки.
    * Модуль при импорте сам поднимает OLED (если он есть) и создаёт
      второй экземпляр OLED_ctrl — учитывайте это при рефакторинге.
===============================================================================
"""

import time
import threading
import statistics
from collections import deque
from gpiozero import TonalBuzzer
import switch as switch
import smbus
import Buzzer

OLED_connection = 1

try:
    import OLED
    screen = OLED.OLED_ctrl()
    screen.start()
    screen.screen_show(6, 'Voltage')
except:
    OLED_connection = 0
    print('OLED disconnected')
    pass

# Initialize buzzer
SINGLE_NOTE = [("C4", 1)]


average_voltage = 0.0

full_voltage = 8.4
WarningThreshold = 6
# read the ADC value of channel 0
ADCVref = 4.93
channel = 0
R15 = 3000
R17 = 1000
DivisionRatio = R17 / (R15 + R17)
    

class ADS7830(object):
    """Минимальный драйвер 8-канального АЦП ADS7830 по I2C."""
    def __init__(self):
        """Открывает I2C-шину 1 и запоминает адрес АЦП.

        Вход:  нет.
        Выход: объект драйвера.
        Адрес 0x48 — стандартный для модуля ADS7830.
        """
        self.cmd = 0x84
        self.bus=smbus.SMBus(1)
        self.address = 0x48 # 0x48 is the default i2c address for ADS7830 Module.   
        
    def analogRead(self, chn): # ADS7830 has 8 ADC input pins, chn:0,1,2,3,4,5,6,7
        """Читает "сырое" значение АЦП с выбранного входа.

        Вход:
          chn — номер входа 0..7 (в проекте используется 0).
        Выход:
          int 0..255 — пропорционально напряжению на входе.
        """
        value = self.bus.read_byte_data(self.address, self.cmd|(((chn<<2 | chn>>1)&0x07)<<4))
        return value



class BatteryLevelMonitor(threading.Thread):
    """Поток непрерывного мониторинга батареи.

    Каждые 100 мс читает АЦП. Накопив 10 значений:
      1) считает медиану;
      2) оставляет только значения, отличающиеся от медианы менее чем на 1 В
         (отбрасывает выбросы);
      3) усредняет оставшиеся -> average_voltage;
      4) выводит напряжение на OLED;
      5) если напряжение < WarningThreshold — печатает предупреждение
         и вызывает trigger_alarm().
    """
    def __init__(self, *args, **kwargs):
        """Создаёт поток и буфер на 10 последних измерений.

        Вход:  *args/**kwargs — для threading.Thread.
        Выход: объект (поток не запущен — нужен .start()).
        """
        super().__init__()
        self.voltage_data = deque(maxlen=10)
        self.adc = ADS7830()
        super(BatteryLevelMonitor, self).__init__(*args, **kwargs)
        self.__flag = threading.Event()
        self.__flag.clear()

    def run(self):
        """Основной цикл мониторинга (выполняется в потоке).

        Вход:  нет.
        Выход: нет (работает бесконечно, пока жив процесс).
        Обновляет глобальную average_voltage.
        """
        global average_voltage
        while True:
            ADCValue = self.adc.analogRead(channel)    # read the ADC value of channel 0
            A0Voltage = ADCValue / 255.0 * ADCVref  # calculate the voltage value
            actual_battery_voltage = A0Voltage / DivisionRatio
            self.voltage_data.append(actual_battery_voltage)
            #print ('ADC Value : %d, Voltage : %.2f, actual_battery_voltage %.2f'%(ADCValue,A0Voltage,actual_battery_voltage))
            if len(self.voltage_data) == self.voltage_data.maxlen:
                median = statistics.median(self.voltage_data)
                filtered_data = [v for v in self.voltage_data if abs(v - median) < 1]

                if filtered_data:
                    average_voltage = sum(filtered_data) / len(filtered_data)
                    if OLED_connection:
                        display_text = f'Voltage {average_voltage:.2f} V'
                        screen.screen_show(6, display_text)
                    if average_voltage < WarningThreshold:
                        print("Warning! The battery level is too low. Please charge in time!")
                        self.trigger_alarm()
                else:
                    print("No valid data after filtering.")
                self.voltage_data.clear()

            time.sleep(0.1)

    def play_note(self):
        """Проигрывает один короткий сигнал (нота C4, 1 секунда) на зуммере.

        Вход/выход: нет.
        Использует глобальный объект Buzzer.tb (TonalBuzzer на GPIO18).
        """
        for note, duration in SINGLE_NOTE:
            Buzzer.tb.play(note)
            time.sleep(float(duration))
        Buzzer.tb.stop()

    def trigger_alarm(self):
        """Разовая тревога: сигнал -> включить порты 1..3 -> пауза 0.5 с ->
        сигнал -> выключить порты.

        Вход/выход: нет.
        """
        self.play_note()
        switch.switch(1, 1)
        switch.switch(2, 1)
        switch.switch(3, 1)
        time.sleep(0.5)
        self.play_note()
        switch.switch(1, 0)
        switch.switch(2, 0)
        switch.switch(3, 0)

    def get_battery_percentage(self):
        """Пересчитывает average_voltage в проценты заряда.

        Вход:  нет.
        Выход: str — целое число процентов.
        Формула: (V - 6.0) / (8.4 - 6.0) * 100.
        ВНИМАНИЕ: значение не ограничивается диапазоном 0..100
        (может быть отрицательным или >100).
        """
        percentage = int((average_voltage - WarningThreshold) / (full_voltage - WarningThreshold) * 100)
        return str(percentage)

if __name__ == "__main__":
    # Самопроверка: запускаем мониторинг и ждём Ctrl+C.
    monitor = BatteryLevelMonitor()
    monitor.start()
    # Setup switches
    switch.switchSetup()
    switch.set_all_switch_off()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Program terminated by user.")
