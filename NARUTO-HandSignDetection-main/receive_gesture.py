
import socket

HOST = '127.0.0.1'
PORT = 5000
BUFFER_SIZE = 256


# Example methods
def rat():
    print("Rat activated!")


def dragon():
    print("Dragon activated!")


# Select a method based on the received gesture
def process_gesture(gesture):

    print(f"Received gesture: {gesture}")

    if gesture == "Ne(Rat)":
        rat()

    elif gesture == "Dragon":
        dragon()

    else:
        print(f"No method assigned to: {gesture}")

    print("-----------------------------")


def main():

    # Create TCP server
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    server.bind((HOST, PORT))
    server.listen(1)

    print(" Naruto Gesture Receiver")
    print(f"Listening on {HOST}:{PORT}...")
    print("Waiting for Python connection...\n")

    # Accept connection from detection program
    client, address = server.accept()

    print(f"Connected to: {address}")
    print("Waiting for gestures...\n")

    try:
        # Receive data
        buffer = ""

        while True:

            data = client.recv(BUFFER_SIZE)

            if not data:
                break

            buffer += data.decode('utf-8')

            # Process complete messages
            while '\n' in buffer:

                gesture, buffer = buffer.split('\n', 1)
                gesture = gesture.strip()

                if gesture:
                    process_gesture(gesture)

    except ConnectionResetError:
        print("Connection lost.")

    finally:
        client.close()
        server.close()

        print("\nPython detection program disconnected.")


if __name__ == '__main__':
    main()
