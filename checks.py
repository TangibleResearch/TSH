import socket

def is_online(host="8.8.8.8", port=53, timeout=3):
    """
    Checks if there is an active internet connection.
    Host: 8.8.8.8 (Google Public DNS)
    Port: 53 (DNS service)
    """
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
        return True
    except socket.error:
        return False

if __name__ == "__main__":
    if is_online():
        print("Connected")
    else:
        print("No Internet")
