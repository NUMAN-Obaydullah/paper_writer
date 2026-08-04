# generator_gui/consumers.py
import json
from channels.generic.websocket import AsyncWebsocketConsumer

class EditorConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # Extract the project ID from the WebSocket URL route
        self.project_id = self.scope['url_route']['kwargs']['project_id']
        self.room_group_name = f'editor_{self.project_id}'

        # Join the room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        await self.accept()

    async def disconnect(self, close_code):
        # Leave the room group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

    # Handle incoming messages from the frontend (Chat & Rewrite)
    async def receive(self, text_data):
        from asgiref.sync import sync_to_async
        data = json.loads(text_data)
        msg_type = data.get('type')

        if msg_type == 'rewrite_request':
            from .tasks import rewrite_snippet_task
            await sync_to_async(rewrite_snippet_task.delay)(
                self.project_id, 
                data.get('text'), 
                data.get('instruction')
            )
        elif msg_type == 'chat_message':
            from .tasks import chat_response_task
            await sync_to_async(chat_response_task.delay)(
                self.project_id,
                data.get('text')
            )

    # This method catches events sent from the Celery worker
    async def editor_update(self, event):
        update_type = event['update_type']
        message = event['message']

        # Forward the message to the frontend browser
        await self.send(text_data=json.dumps({
            'type': update_type,
            'data': message
        }))
