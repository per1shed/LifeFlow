from aiogram.fsm.state import State, StatesGroup


class SleepManualStates(StatesGroup):
    waiting_interval = State()
    waiting_wake = State()
