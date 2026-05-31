from pydantic import BaseModel


class Song(BaseModel):
    song: str
    message: str = ""
