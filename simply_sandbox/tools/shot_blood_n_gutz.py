"""Capture the five-click Classic 2D title-screen easter egg."""
import os,sys,threading
from pathlib import Path
os.environ.setdefault('SDL_VIDEODRIVER','dummy');os.environ.setdefault('SDL_AUDIODRIVER','dummy')
ROOT=Path(__file__).resolve().parent.parent;sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
import pygame
import record_footage as rf,record_gameplay as rg
OUT=Path('/home/user/beta03_footage')
def drive():
 try:
  from game.settings import MENU_2D
  rg.wait(lambda:rg.game.state=='intro',30,'intro');rg.game.settings.menu_style=MENU_2D
  rg.hold(.3);rg.post_click((640,360));rg.wait(lambda:rg.game.state=='menu',10,'classic menu');rg.hold(.5)
  pos=rg.game._logo_center()
  for _ in range(5):rg.post_click(pos);rg.hold(.14)
  rg.wait(lambda:rg.game.blood_n_gutz,5,'easter egg');rg.hold(.8)
  rg.rec.still_req='blood_n_gutz_easter_egg';rg.hold(.5)
 except Exception:
  import traceback;traceback.print_exc()
 finally:rg.game.running=False
def main():
 OUT.mkdir(exist_ok=True);from game.app import Game
 rg.game=Game();rg.rec=rf.Recorder(OUT/'blood_n_gutz.mp4');rf.game=rg.game;rf.rec=rg.rec
 pygame.key.get_pressed=lambda:rg.KEYS;pygame.key.get_mods=lambda:0;pygame.mouse.get_pressed=lambda:(0,0,0);pygame.event.get_grab=lambda:False
 real=pygame.display.flip
 def flip():rg.rec.grab();real()
 pygame.display.flip=flip;pygame.mouse.get_pos=lambda:rg.rec.mouse
 t=threading.Thread(target=drive,daemon=True);t.start();rg.game.run();t.join(5);rg.rec.close();rg.rec.stills.pop('_probe',None);rf.write_stills(rg.rec.stills,OUT)
if __name__=='__main__':main()
