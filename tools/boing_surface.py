"""Isolated RGB/action adapter for the optional boing-gym package. No OS input."""
import json
import os
import sys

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


def main():
    import boing_gym
    import gymnasium as gym
    import pygame

    surface = None
    game = gym.make("Boing-v0", obs_mode="rgb")
    try:
        frame, _ = game.reset(seed=int(sys.argv[1]))
        if sys.argv[2] == "show":
            pygame.display.init()
            surface = pygame.display.set_mode(frame.shape[1::-1])
            pygame.display.set_caption("Lucy   |   Boing!   |   Esc ile durdur")
        score = [0, 0]
        done = False
        while True:
            if surface is not None:
                pygame.surfarray.blit_array(surface, frame.swapaxes(0, 1))
                pygame.display.flip()
            print(json.dumps([measure(frame), score, done]), flush=True)
            if done:
                break
            line = sys.stdin.readline()
            if not line:
                break
            if surface is not None:
                if any(e.type in (pygame.QUIT, pygame.WINDOWFOCUSLOST) or
                       (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE) for e in pygame.event.get()):
                    print("null", flush=True)
                    break
            action = {"-1": boing_gym.UP, "0": boing_gym.STAY, "1": boing_gym.DOWN}[line.strip()]
            frame, reward, end, limit, _ = game.step(action)
            done = bool(end or limit)
            if reward:
                score[int(reward < 0)] += 1
    finally:
        game.close()


if __name__ == "__main__":
    main()
