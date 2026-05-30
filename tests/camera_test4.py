from picamera2 import Picamera2
import cv2
import time

picam2 = Picamera2()
picam2.configure(picam2.create_still_configuration())
picam2.start()

while True:
    a = input("Enter to take a picture, q to quit\n")
    if a == "":
        frame = picam2.capture_array()
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        cv2.imwrite(f"image_{int(time.time())}.jpg", frame)
    elif a == "q":
        break
picam2.stop()
