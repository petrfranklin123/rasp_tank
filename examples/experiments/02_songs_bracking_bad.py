#!/usr/bin/env python3
"""
===============================================================================
ПРИМЕР 02_Buzzer_BreakingBad.py — мелодия из сериала «Во все тяжкие»
===============================================================================
ЧТО ДЕЛАЕТ:
    Играет припев песни "Baby Blue" (Badfinger) — финальная сцена сериала
    "Breaking Bad" — на пассивном зуммере (GPIO18).
    Ноты задаются парами [нота, длительность_сек]; None = пауза.

АППАРАТНАЯ ЧАСТЬ:
    TonalBuzzer на GPIO18 (BCM).

ФУНКЦИИ:
    play(tune) — проигрывает список пар [нота, длительность], в конце tb.stop().

ЗАПУСК:  sudo python3 02_Buzzer_BreakingBad.py    (Ctrl+C для выхода)
===============================================================================
"""
from gpiozero import TonalBuzzer
from time import sleep

# Initialize a TonalBuzzer connected to GPIO18 (BCM)
tb = TonalBuzzer(18)

# "Baby Blue" — Badfinger (припев)
# Мелодия: Guess I got what I deserved...
SONG = [
    # "Guess I got what I deserved"
    ["G4", 0.25], ["A4", 0.25], ["B4", 0.25], ["C5", 0.5],
    ["B4", 0.25], ["A4", 0.25], ["G4", 0.5], [None, 0.1],

    # "Kept you waiting there too long, my love"
    ["E4", 0.25], ["G4", 0.25], ["A4", 0.25], ["B4", 0.5],
    ["A4", 0.25], ["G4", 0.25], ["E4", 0.5], [None, 0.1],

    # "All that time without a word"
    ["G4", 0.25], ["A4", 0.25], ["B4", 0.25], ["C5", 0.5],
    ["D5", 0.25], ["C5", 0.25], ["B4", 0.5], [None, 0.1],

    # "Didn't know you'd think that I'd forget"
    ["E5", 0.25], ["D5", 0.25], ["C5", 0.25], ["B4", 0.5],
    ["A4", 0.25], ["G4", 0.25], ["A4", 0.5], [None, 0.1],

    # "Or I'd regret"
    ["B4", 0.25], ["C5", 0.25], ["B4", 0.25], ["A4", 0.5],
    ["G4", 0.75], [None, 0.2],

    # "The special love I have for you"
    ["G4", 0.25], ["A4", 0.25], ["B4", 0.25], ["C5", 0.5],
    ["B4", 0.25], ["A4", 0.25], ["G4", 0.5], [None, 0.1],

    # "My baby blue"
    ["E4", 0.25], ["G4", 0.25], ["A4", 0.5], ["G4", 0.25],
    ["E4", 0.75], [None, 0.3],
]


def play(tune):
    """
    Play a musical tune using the buzzer.
    :param tune: List of pairs [note, duration],
                 where each pair represents a note and its duration.
    """
    for note, duration in tune:
        print(note)          # Output the current note being played
        tb.play(note)        # Play the note on the buzzer
        sleep(float(duration))  # Delay for the duration of the note
    tb.stop()                # Stop playing after the tune is complete


if __name__ == "__main__":
    try:
        play(SONG)  # Execute the play function to start playing the tune.

    except KeyboardInterrupt:
        # Handle KeyboardInterrupt for graceful termination
        pass