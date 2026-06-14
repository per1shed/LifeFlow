from aiogram.fsm.state import State, StatesGroup


class GoalStates(StatesGroup):
    waiting_bed_time = State()
    waiting_wake_time = State()
