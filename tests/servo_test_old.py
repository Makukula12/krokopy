from gpiozero import Servo
from time import sleep

# Tune these if needed
servo = Servo(
    17,
    min_pulse_width=0.5/1000,   # 0.5 ms
    max_pulse_width=2.5/1000    # 2.5 ms
)

while True:
    # Sweep from -1 to +1
    for pos in [x / 50 for x in range(-50, 51)]:
        servo.value = pos
        sleep(0.03)

    # Sweep back
    for pos in [x / 50 for x in range(50, -51, -1)]:
        servo.value = pos
        sleep(0.03)

