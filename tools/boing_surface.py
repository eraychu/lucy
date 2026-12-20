"""Isolated RGB/action adapter for the optional boing-gym package. No OS input."""
import json
import os
import queue
import sys
import threading

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import cv2


def measure(rgb):
    """Locate highlights and coloured end caps in the rendered artwork, anywhere in the frame."""
    bright = cv2.inRange(rgb, (206, 206, 206), (255, 255, 255))
    stats = cv2.connectedComponentsWithStats(bright)[2][1:]
    spots = [(int(x)+2, int(y)+4) for x, y, w, h, area in stats
             if w == h == 4 and area == 12]
    if len(spots) != 1:
        return {}
    red, green, blue = cv2.split(rgb)
    caps = cv2.findNonZero(cv2.inRange(cv2.subtract(green, cv2.max(red, blue)), 41, 255))
    if caps is None:
        return {}
    x, y, w, h = cv2.boundingRect(caps)
    if not (8 <= w <= 28 and 100 <= h <= 130):
        return {}
    return {"self": [x+w//2, y+h//2], "orb": spots[0], "center": [rgb.shape[1]//2, rgb.shape[0]//2]}


def _commands(commands):
    # The parent sends exactly one line per observation. Don't hold stdin's
    # buffered lock at shutdown if the user closes a paused game.
    buf = b""
    try:
        while chunk := os.read(sys.stdin.fileno(), 32):
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                commands.put(line.decode("ascii"))
    except (OSError, UnicodeDecodeError):
        pass
    finally:
        commands.put("")


def _focused_command(pygame, commands):
    # Keep pumping events even while the parent waits for speech recognition.
    while True:
        for event in pygame.event.get():
            if event.type in (pygame.QUIT, pygame.WINDOWFOCUSLOST) or (
                    event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                return ""
        try:
            line = commands.get(timeout=0.03)
        except queue.Empty:
            continue
        pygame.event.pump()
        return line if pygame.key.get_focused() else ""


def main():
    import boing_gym
    import gymnasium as gym

    pygame = None
    surface = None
    commands = None
    game = gym.make("Boing-v0", obs_mode="rgb")
    try:
        frame, _ = game.reset(seed=int(sys.argv[1]))
        if sys.argv[2] == "show":
            import pygame as _pygame

            pygame = _pygame
            pygame.display.init()
            surface = pygame.display.set_mode(frame.shape[1::-1])
            pygame.display.set_caption("Lucy   |   Boing!   |   Esc ile durdur")
            commands = queue.Queue()
            threading.Thread(target=_commands, args=(commands,), daemon=True).start()
        score = [0, 0]
        done = False
        actions = {"-1": boing_gym.UP, "0": boing_gym.STAY, "1": boing_gym.DOWN}
        while True:
            if surface is not None:
                pygame.surfarray.blit_array(surface, frame.swapaxes(0, 1))
                pygame.display.flip()
            print(json.dumps([measure(frame), score, done]), flush=True)
            if done:
                break
            line = _focused_command(pygame, commands) if surface is not None else sys.stdin.readline()
            action = actions.get(line.strip()) if line else None
            if action is None:
                print("null", flush=True)
                break
            frame, reward, end, limit, _ = game.step(action)
            done = bool(end or limit)
            if reward:
                score[int(reward < 0)] += 1
    finally:
        game.close()
        if pygame is not None:
            pygame.quit()


if __name__ == "__main__":
    main()
