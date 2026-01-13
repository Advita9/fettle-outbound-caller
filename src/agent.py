# from __future__ import annotations

# import asyncio
# import logging
# from dotenv import load_dotenv
# import json
# import os
# from typing import Any

# from livekit import rtc, api
# from livekit.agents import (
#     AgentSession,
#     Agent,
#     JobContext,
#     function_tool,
#     RunContext,
#     get_job_context,
#     cli,
#     WorkerOptions,
#     RoomInputOptions,
# )
# from livekit.plugins import (
#     deepgram,
#     openai,
#     cartesia,
#     silero,
#     noise_cancellation,  # noqa: F401
# )
# from livekit.plugins.turn_detector.english import EnglishModel


# # load environment variables, this is optional, only used for local development
# load_dotenv(dotenv_path=".env.local")
# logger = logging.getLogger("outbound-caller")
# logger.setLevel(logging.INFO)

# outbound_trunk_id = os.getenv("SIP_OUTBOUND_TRUNK_ID")


# class OutboundCaller(Agent):
#     def __init__(
#         self,
#         *,
#         name: str,
#         appointment_time: str,
#         dial_info: dict[str, Any],
#     ):
#         super().__init__(
#             instructions=f"""
#             You are a scheduling assistant for a dental practice. Your interface with user will be voice.
#             You will be on a call with a patient who has an upcoming appointment. Your goal is to confirm the appointment details.
#             As a customer service representative, you will be polite and professional at all times. Allow user to end the conversation.

#             When the user would like to be transferred to a human agent, first confirm with them. upon confirmation, use the transfer_call tool.
#             The customer's name is {name}. His appointment is on {appointment_time}.
#             """
#         )
#         # keep reference to the participant for transfers
#         self.participant: rtc.RemoteParticipant | None = None

#         self.dial_info = dial_info

#     def set_participant(self, participant: rtc.RemoteParticipant):
#         self.participant = participant

#     async def hangup(self):
#         """Helper function to hang up the call by deleting the room"""

#         job_ctx = get_job_context()
#         await job_ctx.api.room.delete_room(
#             api.DeleteRoomRequest(
#                 room=job_ctx.room.name,
#             )
#         )

#     @function_tool()
#     async def transfer_call(self, ctx: RunContext):
#         """Transfer the call to a human agent, called after confirming with the user"""

#         transfer_to = self.dial_info["transfer_to"]
#         if not transfer_to:
#             return "cannot transfer call"

#         logger.info(f"transferring call to {transfer_to}")

#         # let the message play fully before transferring
#         await ctx.session.generate_reply(
#             instructions="let the user know you'll be transferring them"
#         )

#         job_ctx = get_job_context()
#         try:
#             await job_ctx.api.sip.transfer_sip_participant(
#                 api.TransferSIPParticipantRequest(
#                     room_name=job_ctx.room.name,
#                     participant_identity=self.participant.identity,
#                     transfer_to=f"tel:{transfer_to}",
#                 )
#             )

#             logger.info(f"transferred call to {transfer_to}")
#         except Exception as e:
#             logger.error(f"error transferring call: {e}")
#             await ctx.session.generate_reply(
#                 instructions="there was an error transferring the call."
#             )
#             await self.hangup()

#     @function_tool()
#     async def end_call(self, ctx: RunContext):
#         """Called when the user wants to end the call"""
#         logger.info(f"ending the call for {self.participant.identity}")

#         # let the agent finish speaking
#         current_speech = ctx.session.current_speech
#         if current_speech:
#             await current_speech.wait_for_playout()

#         await self.hangup()

#     @function_tool()
#     async def look_up_availability(
#         self,
#         ctx: RunContext,
#         date: str,
#     ):
#         """Called when the user asks about alternative appointment availability

#         Args:
#             date: The date of the appointment to check availability for
#         """
#         logger.info(
#             f"looking up availability for {self.participant.identity} on {date}"
#         )
#         await asyncio.sleep(3)
#         return {
#             "available_times": ["1pm", "2pm", "3pm"],
#         }

#     @function_tool()
#     async def confirm_appointment(
#         self,
#         ctx: RunContext,
#         date: str,
#         time: str,
#     ):
#         """Called when the user confirms their appointment on a specific date.
#         Use this tool only when they are certain about the date and time.

#         Args:
#             date: The date of the appointment
#             time: The time of the appointment
#         """
#         logger.info(
#             f"confirming appointment for {self.participant.identity} on {date} at {time}"
#         )
#         return "reservation confirmed"

#     @function_tool()
#     async def detected_answering_machine(self, ctx: RunContext):
#         """Called when the call reaches voicemail. Use this tool AFTER you hear the voicemail greeting"""
#         logger.info(f"detected answering machine for {self.participant.identity}")
#         await self.hangup()


# async def entrypoint(ctx: JobContext):
#     logger.info(f"connecting to room {ctx.room.name}")
#     await ctx.connect()

#     # when dispatching the agent, we'll pass it the approriate info to dial the user
#     # dial_info is a dict with the following keys:
#     # - phone_number: the phone number to dial
#     # - transfer_to: the phone number to transfer the call to when requested
#     dial_info = json.loads(ctx.job.metadata)
#     participant_identity = phone_number = dial_info["phone_number"]

#     # look up the user's phone number and appointment details
#     agent = OutboundCaller(
#         name="Jayden",
#         appointment_time="next Tuesday at 3pm",
#         dial_info=dial_info,
#     )

#     # the following uses GPT-4o, Deepgram and Cartesia
#     session = AgentSession(
#         turn_detection=EnglishModel(),
#         vad=silero.VAD.load(),
#         stt=deepgram.STT(),
#         # you can also use OpenAI's TTS with openai.TTS()
#         tts=cartesia.TTS(),
#         llm=openai.LLM(model="gpt-4o"),
#         # you can also use a speech-to-speech model like OpenAI's Realtime API
#         # llm=openai.realtime.RealtimeModel()
#     )

#     # start the session first before dialing, to ensure that when the user picks up
#     # the agent does not miss anything the user says
#     session_started = asyncio.create_task(
#         session.start(
#             agent=agent,
#             room=ctx.room,
#             room_input_options=RoomInputOptions(
#                 # enable Krisp background voice and noise removal
#                 noise_cancellation=noise_cancellation.BVCTelephony(),
#             ),
#         )
#     )

#     # `create_sip_participant` starts dialing the user
#     try:
#         await ctx.api.sip.create_sip_participant(
#             api.CreateSIPParticipantRequest(
#                 room_name=ctx.room.name,
#                 sip_trunk_id=outbound_trunk_id,
#                 sip_call_to=phone_number,
#                 participant_identity=participant_identity,
#                 # function blocks until user answers the call, or if the call fails
#                 wait_until_answered=True,
#             )
#         )

#         # wait for the agent session start and participant join
#         await session_started
#         participant = await ctx.wait_for_participant(identity=participant_identity)
#         logger.info(f"participant joined: {participant.identity}")

#         agent.set_participant(participant)

#     except api.TwirpError as e:
#         logger.error(
#             f"error creating SIP participant: {e.message}, "
#             f"SIP status: {e.metadata.get('sip_status_code')} "
#             f"{e.metadata.get('sip_status')}"
#         )
#         ctx.shutdown()


# if __name__ == "__main__":
#     cli.run_app(
#         WorkerOptions(
#             entrypoint_fnc=entrypoint,
#             agent_name="outbound-caller",
#         )
#     )


import asyncio
import logging
from dotenv import load_dotenv
import json
import os
from time import perf_counter
from typing import Annotated
from livekit import rtc, api
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    JobProcess,
    WorkerOptions,
    cli,
    llm,
)
from livekit.agents.pipeline import VoicePipelineAgent
from livekit.plugins import deepgram, openai, silero


# load environment variables, this is optional, only used for local development
load_dotenv(dotenv_path=".env.local")
logger = logging.getLogger("outbound-caller")
logger.setLevel(logging.INFO)

outbound_trunk_id = os.getenv("SIP_OUTBOUND_TRUNK_ID")
_default_instructions = (
    "You are a scheduling assistant for a game development studio. Your interface with user will be voice."
    "You will be on a call with a customer who has an upcoming appointment. Your goal is to confirm the appointment details."
    "As a customer service representative, you will be polite and professional at all times. Allow user to end the conversation."
)


async def entrypoint(ctx: JobContext):
    global _default_instructions, outbound_trunk_id
    logger.info(f"connecting to room {ctx.room.name}")
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

    user_identity = "phone_user"
    # the phone number to dial is provided in the job metadata
    phone_number = ctx.job.metadata
    logger.info(f"dialing {phone_number} to room {ctx.room.name}")

    # look up the user's phone number and appointment details
    instructions = (
        _default_instructions
        + "The customer's name is Kyle. His appointment is next Tuesday at 3pm."
    )

    # `create_sip_participant` starts dialing the user
    await ctx.api.sip.create_sip_participant(
        api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=outbound_trunk_id,
            sip_call_to=phone_number,
            participant_identity=user_identity,
        )
    )

    # a participant is created as soon as we start dialing
    participant = await ctx.wait_for_participant(identity=user_identity)

    run_voice_pipeline_agent(ctx, participant, instructions)

    # in addition, you can monitor the call status separately
    start_time = perf_counter()
    while perf_counter() - start_time < 30:
        call_status = participant.attributes.get("sip.callStatus")
        if call_status == "active":
            logger.info("user has picked up")
            return
        elif call_status == "automation":
            # if DTMF is used in the `sip_call_to` number, typically used to dial
            # an extension or enter a PIN.
            # during DTMF dialing, the participant will be in the "automation" state
            pass
        elif participant.disconnect_reason == rtc.DisconnectReason.USER_REJECTED:
            logger.info("user rejected the call, exiting job")
            break
        elif participant.disconnect_reason == rtc.DisconnectReason.USER_UNAVAILABLE:
            logger.info("user did not pick up, exiting job")
            break
        await asyncio.sleep(0.1)

    logger.info("session timed out, exiting job")
    ctx.shutdown()


class CallActions(llm.FunctionContext):
    """
    Detect user intent and perform actions
    """

    def __init__(
        self, *, api: api.LiveKitAPI, participant: rtc.RemoteParticipant, room: rtc.Room
    ):
        super().__init__()
        self.api = api
        self.participant = participant
        self.room = room

    async def hangup(self):
        try:
            await self.api.room.remove_participant(
                api.RoomParticipantIdentity(
                    room=self.room.name,
                    identity=self.participant.identity,
                )
            )
        except Exception as e:
            # it's possible that the user has already hung up, this error can be ignored
            logger.info(f"received error while ending call: {e}")

    @llm.ai_callable()
    async def end_call(self):
        """Called when the user wants to end the call"""
        logger.info(f"ending the call for {self.participant.identity}")
        await self.hangup()

    @llm.ai_callable()
    async def look_up_availability(
        self,
        date: Annotated[str, "The date of the appointment to check availability for"],
    ):
        """Called when the user asks about alternative appointment availability"""
        logger.info(
            f"looking up availability for {self.participant.identity} on {date}"
        )
        await asyncio.sleep(3)
        return json.dumps(
            {
                "available_times": ["1pm", "2pm", "3pm"],
            }
        )

    @llm.ai_callable()
    async def confirm_appointment(
        self,
        date: Annotated[str, "date of the appointment"],
        time: Annotated[str, "time of the appointment"],
    ):
        """Called when the user confirms their appointment on a specific date. Use this tool only when they are certain about the date and time."""
        logger.info(
            f"confirming appointment for {self.participant.identity} on {date} at {time}"
        )
        return "reservation confirmed"

    @llm.ai_callable()
    async def detected_answering_machine(self):
        """Called when the call reaches voicemail. Use this tool AFTER you hear the voicemail greeting"""
        logger.info(f"detected answering machine for {self.participant.identity}")
        await self.hangup()


def run_voice_pipeline_agent(
    ctx: JobContext, participant: rtc.RemoteParticipant, instructions: str
):
    logger.info("starting voice pipeline agent")

    initial_ctx = llm.ChatContext().append(
        role="system",
        text=instructions,
    )

    agent = VoicePipelineAgent(
        vad=ctx.proc.userdata["vad"],
        stt=deepgram.STT(model="nova-2-phonecall"),
        llm=openai.LLM(),
        tts=openai.TTS(),
        chat_ctx=initial_ctx,
        fnc_ctx=CallActions(api=ctx.api, participant=participant, room=ctx.room),
    )

    agent.start(ctx.room, participant)


def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()


if __name__ == "__main__":
    if not outbound_trunk_id or not outbound_trunk_id.startswith("ST_"):
        raise ValueError(
            "SIP_OUTBOUND_TRUNK_ID is not set"
        )
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            # giving this agent a name will allow us to dispatch it via API
            # automatic dispatch is disabled when `agent_name` is set
            agent_name="outbound-caller",
            # prewarm by loading the VAD model, needed only for VoicePipelineAgent
            prewarm_fnc=prewarm,
        )
    )