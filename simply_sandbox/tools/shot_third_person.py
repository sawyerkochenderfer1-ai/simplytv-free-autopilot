"""Third-person proof screenshot."""
import os,sys,threading
from pathlib import Path
os.environ.setdefault('SDL_VIDEODRIVER','offscreen');os.environ.setdefault('SDL_AUDIODRIVER','dummy')
ROOT=Path(__file__).resolve().parent.parent;sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
import pygame
import record_footage as rf,record_gameplay as rg
OUT=Path('/home/user/beta02_footage')
def drive():
 try:
  from game.world.sandbox import MAP_ROOM
  rg.wait(lambda:rg.game.state=='intro',30,'intro');rg.hold(.4);rg.post_click((640,360))
  rg.wait(lambda:rg.game.state=='menu' and rg.game.menu3d and rg.game.menu3d.ok,30,'menu');rg.wait(lambda:rg.game.menu3d.t>3.2,30,'settled')
  rg.game.state='mapselect';rg.hold(.2);r=[r for n,r in rg.game._map_cards() if n==MAP_ROOM][0];rg.post_click(r.center)
  rg.wait(lambda:rg.game.state=='sandbox' and rg.game.sandbox,25,'room');rg.hold(1)
  rg.post_key(pygame.K_c);rg.hold(1.5);rg.rec.still_req='third_person_gameplay';rg.hold(.6)
  # Turn only the cosmetic avatar toward the chase camera for a face/glove
  # proof still; normal gameplay remains the conventional rear view.
  sb=rg.game.sandbox;real_update=sb._update_player_avatar
  def front(dt):
   real_update(dt);sb.avatar.yaw=(sb.player.yaw+180.0)%360.0
  sb._update_player_avatar=front;sb.third_person_distance=3.0
  rg.hold(1.0);rg.rec.still_req='third_person_front_detail';rg.hold(.6)
  sb.third_person_distance=1.55
  rg.hold(.8);rg.rec.still_req='third_person_hand_close';rg.hold(.6)
 except Exception:
  import traceback;traceback.print_exc()
 finally:rg.game.running=False
def main():
 OUT.mkdir(exist_ok=True);from game.app import Game
 rg.game=Game();rg.rec=rf.Recorder(OUT/'third_person.mp4');rf.game=rg.game;rf.rec=rg.rec
 pygame.key.get_pressed=lambda:rg.KEYS;pygame.key.get_mods=lambda:0;pygame.mouse.get_pressed=lambda:(0,0,0);pygame.event.get_grab=lambda:True
 real=pygame.display.flip
 def flip():rg.rec.grab();real()
 pygame.display.flip=flip;pygame.mouse.get_pos=lambda:rg.rec.mouse
 t=threading.Thread(target=drive,daemon=True);t.start();rg.game.run();t.join(5);rg.rec.close();rg.rec.stills.pop('_probe',None);rf.write_stills(rg.rec.stills,OUT)
if __name__=='__main__':main()
