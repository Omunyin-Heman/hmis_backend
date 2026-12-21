import json
from channels.generic.websocket import AsyncWebsocketConsumer


class DashboardConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        print("==== CONNECT ATTEMPT ====")

        await self.accept()

        print("Accepted")

        await self.send(
            text_data=json.dumps({
                "type": "connected"
            })
        )

    async def disconnect(self, code):
        print("Disconnected", code)

    async def receive(self, text_data=None, bytes_data=None):
        print("Received:", text_data)