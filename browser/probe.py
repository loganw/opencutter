# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional macOS-native read-only feasibility probe. Never initializes or moves a tool.
Run only once Studio has released the machine: PYTHONPATH=src .venv/bin/python browser/probe.py
No device addresses, serial numbers or raw advertisement data are printed or stored.
"""
import asyncio
import contextlib
from bleak import BleakClient, BleakScanner
from opencutter.device.link import SafeLink
from opencutter.device.protocol import SERVICE, CHAR_DATA, CHAR_REPLY, CHAR_STATUS
from opencutter.device.transport import DeviceRef

class NativeTransport:
    has_status_channel = True
    def __init__(self, device):
        self.ref = DeviceRef('ble', device.address, '')
        self.disconnected = asyncio.Event()
        self.client = BleakClient(device, disconnected_callback=lambda _: self.disconnected.set())
    def is_up(self): return self.client.is_connected
    async def connect(self, timeout): await asyncio.wait_for(self.client.connect(), timeout)
    async def subscribe(self, on_reply, on_status):
        await self.client.start_notify(CHAR_REPLY, lambda _, data: on_reply(bytes(data)))
        await self.client.start_notify(CHAR_STATUS, lambda _, data: on_status(bytes(data)))
    async def unsubscribe(self):
        for char in (CHAR_REPLY, CHAR_STATUS):
            with contextlib.suppress(Exception): await self.client.stop_notify(char)
    async def write(self, data):
        # This probe cannot send a job, stop, handshake or setting even through SafeLink.
        if data not in (b'\x1b\x05', b'FG\x03'):
            raise ValueError('Read-only probe: query refused')
        await self.client.write_gatt_char(CHAR_DATA, data, response=True)
    async def max_write(self): return 20
    async def release(self): pass
    async def disconnect(self): await self.client.disconnect()

async def main():
    devices = await BleakScanner.discover(timeout=8, service_uuids=[SERVICE])
    candidates = [d for d in devices if (d.name or '').upper().startswith('CAMEO 4 PLUS')]
    print(f'Cameo 4 Plus advertisements found: {len(candidates)}')
    if len(candidates) != 1:
        print('No connection attempted. Exactly one Plus must be visible; close Studio’s connection first.')
        return
    transport = NativeTransport(candidates[0]); link = SafeLink(transport)
    try:
        await link.open()
        status = await link.esc_query(5)
        print('Status:', {'0':'Ready','1':'Busy','2':'Load media','3':'Paused','4':'Cancelling','5':'Rejected'}.get(status, 'Unrecognized'))
        if status not in ('0', '2'):
            print('Machine is occupied; no further query sent.'); return
        model = await link.query('FG')
        from opencutter.machines import detect
        detection = detect(model)
        # Print only registry identity, not arbitrary device-supplied text.
        print('Plus identity recognized:', bool(detection.profile and detection.profile.id == 'cameo4_plus'))
        print('This is read-only proof, not a motion/cancel or firmware-compatibility test.')
    finally:
        await link.close(); await transport.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
