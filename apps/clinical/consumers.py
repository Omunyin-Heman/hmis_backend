import json

from channels.generic.websocket import AsyncWebsocketConsumer


# ==========================================================
# VITALS CONSUMER
# ==========================================================

class VitalConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.encounter_id = self.scope["url_route"]["kwargs"]["encounter_id"]
        self.room_group_name = f"vitals_{self.encounter_id}"

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.channel_layer.group_add(
            "global_alerts",
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

        await self.channel_layer.group_discard(
            "global_alerts",
            self.channel_name
        )

    async def vitals_update(self, event):
        await self.send(text_data=json.dumps(event["data"]))

    async def send_alert(self, event):
        await self.send(text_data=json.dumps(event["data"]))


# ==========================================================
# ICU VITALS CONSUMER
# ==========================================================

class ICUVitalsConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.encounter_id = self.scope["url_route"]["kwargs"]["encounter_id"]
        self.group_name = f"vitals_{self.encounter_id}"

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def vitals_update(self, event):
        await self.send(text_data=json.dumps({
            "type": "vitals_update",
            "data": event["data"]
        }))


# ==========================================================
# ICU ALERT CONSUMER
# ==========================================================

class ICUAlertConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.group_name = "global_alerts"

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def send_alert(self, event):
        await self.send(text_data=json.dumps({
            "type": "alert",
            "data": event["data"]
        }))


# ==========================================================
# ICU MONITOR CONSUMER
# ==========================================================

class ICUMonitorConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.encounter_id = self.scope["url_route"]["kwargs"]["encounter_id"]
        self.group_name = f"icu_{self.encounter_id}"

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def vitals_update(self, event):
        await self.send(text_data=json.dumps({
            "type": "vitals",
            "data": event["data"]
        }))


# ==========================================================
# ICU CLINICAL EVENTS CONSUMER
# ==========================================================

class ICUConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.encounter_id = self.scope["url_route"]["kwargs"]["encounter_id"]
        self.group_name = f"icu_{self.encounter_id}"

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def clinical_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "event",
            "data": event["data"]
        }))

    async def vitals_update(self, event):
        await self.send(text_data=json.dumps({
            "type": "vitals",
            "data": event["data"]
        }))

    async def send_alert(self, event):
        await self.send(text_data=json.dumps({
            "type": "alert",
            "data": event["data"]
        }))