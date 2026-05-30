import RPi.GPIO as GPIO
import time

# GPIO pin numbers (BCM mode)
BUTTON1_PIN = 33
BUTTON2_PIN = 37

# Setup
GPIO.setmode(GPIO.BOARD)  # BOARD mode corresponds to the pin numbers on Pi header
GPIO.setup(BUTTON1_PIN, GPIO.IN)  # Already has external pullup
GPIO.setup(BUTTON2_PIN, GPIO.IN)

print("Press Ctrl+C to exit")

try:
    while True:
        if GPIO.input(BUTTON1_PIN) == GPIO.LOW:  # Button pressed
            print("Button 1 pressed!")
            while GPIO.input(BUTTON1_PIN) == GPIO.LOW:
                time.sleep(0.01)  # Wait for release to avoid multiple prints

        if GPIO.input(BUTTON2_PIN) == GPIO.LOW:
            print("Button 2 pressed!")
            while GPIO.input(BUTTON2_PIN) == GPIO.LOW:
                time.sleep(0.01)

        time.sleep(0.01)  # Polling delay

except KeyboardInterrupt:
    print("\nExiting...")

finally:
    GPIO.cleanup()
