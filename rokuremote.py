import pycurl
import re
import readchar
import socket
import xml.etree.ElementTree as ET
from io import BytesIO

# This is a simple script to control a Roku TV with
# External Control Protocol over a local network.
# It finds Roku devices on the network,verifies ECP is enabled,
# and sends http requests to control the TV from your computer.

                                ###########################
                                ######   CONSTANTS   ######
                                ###########################

CONN_TIMEOUT = 5
CMD_CONN_TIMEOUT = 1
TCP_ECP_PORT = 8060     
UDP_SSDP_PORT = 1900
IPV4_MULTICAST = "239.255.255.250"
                                
                                ###########################
                                ###### VariableDecs  ######
                                ###########################

roku_ip = None
connAttempts = 5

                                ###########################
                                ###### function_defs ######
                                ###########################

def roku_ssdp():
    """ Returns IP addresses for Roku devices on the network """
    
    # helpers
    def broadcast_ssdp(ssdpMessage: str):
        """ Broadcasts a multicast message to get SSDP response """

        ssdpSock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        ssdpSock.settimeout(CONN_TIMEOUT)
        ssdpSock.bind(('',UDP_SSDP_PORT))

        print("[+] Starting scan for Roku Devices")
        ssdpSock.sendto(ssdpMessage.encode("utf-8"), (IPV4_MULTICAST,UDP_SSDP_PORT))

        responseData, addr = ssdpSock.recvfrom(1024)
        
        print(f"[+] Found device at {addr}") 
        return responseData

    def parse_ssdp_to_dict(response: str) -> dict:
        """ Parses the SSDP response into a dictionary """
    
        lineList = response.splitlines()
        headers = {}

        if not lineList:
            return headers

        # Extract status line
        headers["_status"] = lineList[0].strip()

        # Extract remaining headers
        for line in lineList[1:]:

            if not line.strip() or ":" not in line:
                continue

            key, value = line.split(":", 1)

            headers[key.strip().lower()] = value.strip()

        return headers
    
    ssdpMessage = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        "MAN: \"ssdp:discover\"\r\n"
        "ST: roku:ecp\r\n"
        "\r\n")
    try:
        responseData = broadcast_ssdp(ssdpMessage)
        SSDP_Dict = parse_ssdp_to_dict(responseData.decode("utf-8"))
        return sanitize_ipv4(SSDP_Dict["location"])

    except Exception as e:
        print(f"[-] {e}")
        return None

def sanitize_ipv4(unsanitized):
    # parses a sanitized IP address from a string, or returns None
    sanitized = re.search(r'(\d{1,3}(?:\.\d{1,3}){3})', unsanitized)
    
    if sanitized is None:
        return None

    return sanitized.group(1)


def validate_roku_ecp(safeIP):
    """this function takes a SANITIZED IP address as a string arguement and 
    returns a "True" if a device supports Roku External Control Protocol."""

    if safeIP is not None:
        response = query_roku_device_info(safeIP)

        # parse XML response
        try:
            root = ET.fromstring(response)

        except Exception as e:
            print(f"[-] Invalid XML response: {e}")
            return False
        
        # get <ecp-setting-mode> to detect ECP status
        if root.find('ecp-setting-mode').text != "enabled":
            print("[-] External Control Protocol isn't enabled on this device")
            return False

        else:
            print("[+] ECP enabled. Connected to Roku Device!")
            return True 

    else:
        print("[-] A valid IPV4 address was not recieved")
        return False

def query_roku_device_info(IPV4_addr):
    """  Send a device info query, and return the response """
    
    responseBuffer = BytesIO()

    query = pycurl.Curl()
    query.setopt(query.URL,
                 "http://" + IPV4_addr + ":" + str(TCP_ECP_PORT) + 
                 "/query/device-info")
    query.setopt(query.TIMEOUT, CONN_TIMEOUT)
    query.setopt(query.WRITEDATA, responseBuffer)

    try:
        query.perform()

    except Exception as e:
        print(f"[-] Failed to reach Roku device: {e}")
        return None

    finally:
        query.close()
    
    return responseBuffer.getvalue()

                                ###########################
                                ######   ClassDefs   ######
                                ###########################

class RokuRemote:
    """ this is a class for handling keyboard input
        and sending ECP commands to Roku devices. """
    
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
                        't' : "sendtext"}

    def sendCommand(self,ECP_Command):
        """ sends control string using a POST request """

        responseBuffer = BytesIO()
        rokuRemote = pycurl.Curl()
        rokuRemote.setopt(rokuRemote.URL, 
                          "http://" + self.IPV4_addr + ":" + str(TCP_ECP_PORT) +
                          "/" + ECP_Command)
        rokuRemote.setopt(rokuRemote.CONNECTTIMEOUT, CMD_CONN_TIMEOUT)
        rokuRemote.setopt(rokuRemote.TIMEOUT, CMD_CONN_TIMEOUT)
        rokuRemote.setopt(rokuRemote.WRITEDATA, responseBuffer)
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
        """ keyboard listener function for reading keyboard input """
        
        keybinds = self.keybinds
        command = None

        while command is None:

            keyboardInput = readchar.readkey()
            command = keybinds.get(keyboardInput, None) 

        # type text isn't a Roku command and instead calls our rokutext func
        if command == "sendtext":
            return self.sendText()
        else:
            return command

    def sendText(self):
        """ Handles Roku's ridiculous method of single char string
        transmission over http """

        print(f"\nWARNING: Sending passwords over HTTP is insecure!"
              f"\n\nEnter Text:")
        rokuString = input()

        for letter in rokuString:
            if letter != ' ':
                self.sendCommand("keypress/Lit_"+letter)

            else:
                self.sendCommand("keypress/Lit_%20")

        return "keypress/enter"

def loop_remote(roku_ip):
# loop the Roku Remote for the rest of the program
    while True:
        myRemote = RokuRemote(roku_ip)
        myRemote.sendCommand(myRemote.listen())
                            
                                ###########################
                                ######  Main Logic   ######
                                ###########################

def main():
    """ Connects to, and controls your RokuTV  """
    
    roku_ip = roku_ssdp()

    for attemptsUsed in range(connAttempts): 
        
        if roku_ip is None:
            print("Please enter Roku IP: ")
            roku_ip=sanitize_ipv4(input())

        elif validate_roku_ecp(roku_ip):
            loop_remote(roku_ip)

        print("[-] Disconnected",
              connAttempts - attemptsUsed, "reconnection attempts remaining..")
    else:
        print("[-] Connection failed. aborting..")

if __name__ == "__main__":
    main()

