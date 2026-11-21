import pycurl
import re
import readchar
import socket
import xml.etree.ElementTree as ET
from io import BytesIO

# This is a simple script to control a Roku TV with External Control Protocol over a local network.
# It validates that an IP address is a ECP enabled Roku device, and sends http requests to control the TV

                                ###### CONSTANTS ######


CONN_TIMEOUT = 5
TCP_ECP_PORT = 8060     
UDP_SSDP_PORT = 1900
IPV4_MULTICAST = "239.255.255.250"

                                ###### Variable Decs ######

# if you know your Roku's IP, place it here to avoid scanning
# helpful if you have multiple Roku devices
roku_ip = None
connAttempts = 5
                                ###### Function Defs ######

def Roku_SSDP():
# this function sends a udp 1900 request to the multicast address to find a roku device.
    
    message = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        "MAN: \"ssdp:discover\"\r\n"
        "ST: roku:ecp\r\n"
        "\r\n")

    try:
        print("[+] Starting scan for Roku Devices")
        sock = create_ssdp_socket()
        sock.sendto(message.encode("utf-8"), (IPV4_MULTICAST, UDP_SSDP_PORT))
        data, addr = sock.recvfrom(1024)

        print(f"[+] Found device at {addr}")
        SSDP_Dict = parse_ssdp_to_dict(data.decode("utf-8"))
        return sanitize_ipv4(SSDP_Dict["location"])

    except Exception as e:
        print(f"[-] {e}")
        return None

def create_ssdp_socket():
# create UDP socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.settimeout(CONN_TIMEOUT)
    sock.bind(('',UDP_SSDP_PORT))
    return sock

def parse_ssdp_to_dict(response: str) -> dict:
    # parses the SSDP response into a dictionary
    headers = {}
    lines = response.split("\r\n")

    # first line is the status line (not a key:value pair)
    if lines:
        headers["_status"] = lines[0]

    for line in lines[1:]:
        if not line.strip():
            continue    # skip empty lines

        if ":" in line:
            key, value = line.split(":", 1)     # split only on first colon
            headers[key.strip().lower()] = value.strip()

    return headers

def sanitize_ipv4(unsanitized):
    # regex checks for ipv4, group(1) returns ONLY the matching portion
    sanitized = re.search(r'(\d{1,3}(?:\.\d{1,3}){3})', unsanitized)
    return sanitized.group(1)

def query_roku_device_info(IPV4_addr):
    # build a curl request to port 8060 for ECP
    buffer = BytesIO()              # response buffer
    query = pycurl.Curl()           # create the curl object
    query.setopt(query.URL, "http://" + IPV4_addr + ":" + str(TCP_ECP_PORT) + "/query/device-info")
    query.setopt(query.TIMEOUT, CONN_TIMEOUT)
    query.setopt(query.WRITEDATA, buffer)      # curl will write to variable

    # handle the actual request
    try:
        query.perform()

    except Exception as e:
        print(f"[-] Failed to reach Roku device: {e}")
        return False        # retry loop

    finally:
        query.close()
    
    return buffer.getvalue()

def validate_RokuECP(IPV4_addr):
# this function takes an IP address as a string arguement and returns a true boolean value if it determines
# a device supports Roku External Control Protocol.

    # set pattern to regex identifying IPV4
    pattern = r"^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$"
    pattern = re.compile(pattern)
    
    # match regex pattern against the entered IP
    if IPV4_addr is not None and re.fullmatch(pattern,IPV4_addr):
        response = query_roku_device_info(IPV4_addr)

        # parse XML response
        try:
            root = ET.fromstring(response)

        except Exception as e:
            print(f"[-] Invalid XML response: {e}")
            return False
        
        # get <ecp-setting-mode> to detect ECP status
        if root.find('ecp-setting-mode').text != "enabled":
            print("[-] External Control Protocol isn't enabled on this device...")
            return False

        else:
            print("[+] ECP enabled. Connected to Roku Device!")
            return True 

    else:
        print("[-] "+IPV4_addr+" is not a valid IPV4 address")
        return False



                                ###### Class Defs ######
   
class RokuECP_Remote:
# this is a class for handling keyboard input, and sending ECP commands to Roku devices.
    
    def __init__(self, IPV4_addr):
        self.IPV4_addr = IPV4_addr
        self.keybinds = {'q' : "keypress/poweroff",
                        'w' : "keypress/poweron",
                        'h' : "keypress/left",
                        'j' : "keypress/down",
                        'k' : "keypress/up",
                        'l' : "keypress/right",
                        ' ' : "keypress/select",
                        'b' : "keypress/back",
                        'u' : "keypress/volumedown",
                        'i' : "keypress/volumeup",
                        'm' : "keypress/volumemute",
                        'e' : "keypress/home",
                        't' : "typetext"}       # special case for typing to Roku

    def sendCommand(self,ECP_Command):
    # This function Posts the control string to the Roku's IP
        if ECP_Command is None:
            return True
        buffer = BytesIO()
        rokuRemote = pycurl.Curl()
        rokuRemote.setopt(rokuRemote.URL, "http://" + self.IPV4_addr + ":" + str(TCP_ECP_PORT) + "/" + ECP_Command)
        rokuRemote.setopt(rokuRemote.CONNECTTIMEOUT, 2)
        rokuRemote.setopt(rokuRemote.TIMEOUT, CONN_TIMEOUT)
        rokuRemote.setopt(rokuRemote.WRITEDATA, buffer)
        rokuRemote.setopt(rokuRemote.POST, 1)
        rokuRemote.setopt(rokuRemote.POSTFIELDS, "")
        try:
            rokuRemote.perform()

        except Exception as e:
            print(f"[-] Could not deliver request: {e}")
            return False

        finally:
            rokuRemote.close()
        return True
     
    def listen(self):
    # listener function for reading keyboard input
        command = None
        while command is None:

            # readchar.readkey() reads input from the console
            keyboardInput = readchar.readkey()

            # use get with None type to continue loop if no key is pressed
            command = self.keybinds.get(keyboardInput, None) 

        # typetext is a special client side command that calls the class function typetext
        if command == "typetext":
            return self.typeText()
        else:
            return command

    def typeText(self):

        print("\nWARNING: Sending passwords over HTTP is insecure!\n\nEnter Text:")
        
        # capture user input and break it down into individual keypress events
        sendString = input()
        for letter in sendString:
            if letter != ' ':
                self.sendCommand("keypress/Lit_"+letter)

            else:
                self.sendCommand("keypress/Lit_%20") # Roku uses select as spaces

        # return enter to the RokuECP_Remote() class call in main       
        return "keypress/enter"

def loop_remote(roku_ip):
# loop the Roku Remote for the rest of the program
    while True:
        myRemote = RokuECP_Remote(roku_ip)
        myRemote.sendCommand(myRemote.listen())
                                 ###### Main Control Structure ######

# validate ip address as a Roku device with ECP enabled
is_RokuECP = False
roku_ip = Roku_SSDP()

for connAttempts in range(5): 
    
    if roku_ip is None:
        print("Please enter Roku IP: ")
        roku_ip=input()

    elif validate_RokuECP(roku_ip):
        loop_remote(roku_ip)
else:
    print("[-] Connection failed. aborting..")

