#!/usr/bin/env python
# File name   : Buzzer.py
# Website     : www.Adeept.com
# Author      : Adeept
# Date        : 2025/04/19
"""
===============================================================================
МОДУЛЬ Buzzer.py — музыкальный зуммер (TonalBuzzer на GPIO18)
===============================================================================
НАЗНАЧЕНИЕ:
    Воспроизводит мелодию ("Happy Birthday") по команде из клиента
    (команда 'Buzzer_Music' в APPServer.py). Также используется модулем
    Voltage.py для звукового сигнала тревоги (напрямую через Buzzer.tb).

АППАРАТНАЯ ЧАСТЬ:
    Пассивный (тональный) зуммер на GPIO18. gpiozero умеет играть ноты
    по имени ('C4', 'G4', 'F5' ...).

ГЛОБАЛЬНЫЙ ОБЪЕКТ tb:
    Единственный TonalBuzzer. Доступен снаружи как Buzzer.tb —
    именно так им пользуется Voltage.BatteryLevelMonitor.play_note().
    Поэтому создавать второй экземпляр TonalBuzzer(18) нельзя
    (GPIO будет занят).

АРХИТЕКТУРА ПОТОКА Player:
    __flag (Event)  — set() = играть, clear() = спать;
    MusicMode       — 0 = стоп, 1 = играть (проверяется в цикле нот,
                      чтобы прервать мелодию сразу после pause()).
===============================================================================
"""

from gpiozero import TonalBuzzer
import time 
import threading
tb = TonalBuzzer(18)
class Player(threading.Thread):
    """Поток воспроизведения мелодии на зуммере."""
    def __init__(self, *args, **kwargs):
        """Готовит мелодию и объект-событие.

        Вход:  *args/**kwargs — для threading.Thread.
        Выход: объект Player (поток не запущен — нужен .start()).

        HAPPY_BIRTHDAY_SONG — список пар [нота, длительность_сек].
        Чтобы добавить свою мелодию: замените этот список или передайте
        собственный tune в play().
        """
        self.HAPPY_BIRTHDAY_SONG = [
            ["G4", 0.3], ["G4", 0.3], ["A4", 0.3], ["G4", 0.3], ["C5", 0.3], ["B4", 0.6],
            ["G4", 0.3], ["G4", 0.3], ["A4", 0.3], ["G4", 0.3], ["D5", 0.3], ["C5", 0.6],
            ["G4", 0.3], ["G4", 0.3], ["C5", 0.3], ["B4", 0.3], ["C5", 0.3], ["B4", 0.3], ["A4", 0.6],
            ["F5", 0.3], ["F5", 0.3], ["B4", 0.3], ["C5", 0.3], ["D5", 0.3], ["C5", 0.6]
        ]
        self.__flag = threading.Event()
        self.__flag.clear()
        self.MusicMode = 0

        super(Player, self).__init__(*args, **kwargs)

    def play(self, tune):
        """Проигрывает мелодию последовательно, нота за нотой.

        Вход:
          tune — список пар [нота, длительность_сек].
        Выход: нет.
        Цикл прерывается, если MusicMode стал 0 (вызван pause()).
        В конце всегда вызывается tb.stop().
        """
        for note, duration in tune:
            if self.MusicMode == 0:
                break
            tb.play(note) 
            time.sleep(float(duration)) 
        tb.stop() 

    def start_playing(self):
        """Запускает (или перезапускает) воспроизведение мелодии.

        Вход/выход: нет.
        Вызывается из APPServer по команде 'Buzzer_Music'.
        """
        self.MusicMode = 1
        self.resume()

    def pause(self):
        """Останавливает мелодию: сбрасывает флаг, глушит зуммер,
        обнуляет MusicMode.

        Вход/выход: нет.
        Вызывается из APPServer по команде 'Buzzer_Music_Off'.
        """
        self.__flag.clear()
        tb.stop()
        self.MusicMode = 0

    def resume(self):
        """Будит поток (разрешает выполнение play())."""
        self.__flag.set()

    def run(self):
        """Тело потока: ждёт start_playing() и играет мелодию.

        Вход/выход: нет.
        Примечание: после окончания мелодии поток НЕ засыпает сам —
        флаг остаётся установленным и мелодия играет по кругу,
        пока не будет вызван pause().
        """
        while True:
            self.__flag.wait()
            try:
                self.play(self.HAPPY_BIRTHDAY_SONG)
            except KeyboardInterrupt:
                self.pause()
                print("Program terminated by user.")

if __name__ == "__main__":
    # Самопроверка: играем 5 секунд и останавливаем.
    player = Player()
    player.start()
    player.start_playing() 
    time.sleep(5)
    player.pause()

