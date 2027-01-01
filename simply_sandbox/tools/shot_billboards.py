"""Proof stills for billboard designs, spawn menu and custom text."""
import os,sys,threading
from pathlib import Path
os.environ.setdefault('SDL_VIDEODRIVER','offscreen'); os.environ.setdefault('SDL_AUDIODRIVER','dummy')
ROOT=Path(__file__).resolve().parent.parent; sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
import numpy as np, pygame
import record_footage as rf, record_gameplay as rg
OUT=ROOT.parent/'footage_04'

def drive():
 try:
  from game.world.sandbox import MAP_ROOM,MAP_CITY,ITEMS
  rg.wait(lambda:rg.game.state=='intro',30,'intro'); rg.hold(.3); rg.post_click((640,360))
  rg.wait(lambda:rg.game.state=='menu' and rg.game.menu3d and rg.game.menu3d.ok,30,'menu'); rg.wait(lambda:rg.game.menu3d.t>3.2,30,'drop')
  rg.game.state='mapselect'; rg.hold(.2); rect=[r for n,r in rg.game._map_cards() if n==MAP_ROOM][0]; rg.post_click(rect.center)
  rg.wait(lambda:rg.game.state=='sandbox' and rg.game.sandbox,25,'sandbox'); sb=rg.game.sandbox; rg.hold(1)
  sb.props.clear(); sb.humans.clear()
  for x,k in [(-6.5,'billboard_arcade'),(0,'billboard_blank'),(6.5,'billboard_space')]:
   p=sb.spawn_prop(k,np.array([x,2.2,8.0],np.float32)); p.vel[:]=0; p.resting=True; p.yaw=0
   if k=='billboard_blank':
    for ch in 'WELCOME TO MY SANDBOX': pygame.event.post(pygame.event.Event(pygame.KEYDOWN,{'key':ord(ch.lower()) if ch!=' ' else pygame.K_SPACE,'unicode':ch,'mod':0}))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,{'key':pygame.K_RETURN,'unicode':'','mod':0}))
    rg.wait(lambda: sb.billboard_edit is None,5,'custom text')
  sb.console.open=False; sb.player.pos=np.array([0,0,18.0],np.float32); sb.player.yaw=-90; sb.player.pitch=-2
  rg.hold(2); rg.rec.still_req='billboards_spawned_custom_text'; rg.hold(.5)
  # spawn menu, props tab, scrolled to billboard tiles (alphabetically first)
  rg.post_key(pygame.K_TAB); rg.wait(lambda:sb.show_menu,5,'menu'); rg.hold(.5)
  menu=sb.spawn_menu; menu.category='prop'; menu.scroll=0; rg.hold(.6); rg.rec.still_req='billboards_spawn_menu'; rg.hold(.5)
  rg.post_key(pygame.K_TAB); rg.hold(.3); sb.set_map(MAP_CITY); rg.hold(1.5)
  sb.player.pos=np.array([18.0,0.0,2.0],np.float32); sb.player.yaw=-90; sb.player.pitch=-5
  rg.hold(1.5); rg.rec.still_req='billboards_city_placement'; rg.hold(.5)
 except Exception:
  import traceback; traceback.print_exc()
 finally: rg.game.running=False

def main():
 OUT.mkdir(exist_ok=True); from game.app import Game
 rg.game=Game(); rg.rec=rf.Recorder(OUT/'billboards_proof.mp4'); rf.game=rg.game; rf.rec=rg.rec
 pygame.key.get_pressed=lambda:rg.KEYS; pygame.key.get_mods=lambda:0; pygame.mouse.get_pressed=lambda:(0,0,0); pygame.event.get_grab=lambda:True
 real=pygame.display.flip
 def flip(): rg.rec.grab(); real()
 pygame.display.flip=flip; pygame.mouse.get_pos=lambda:rg.rec.mouse
 t=threading.Thread(target=drive,daemon=True);t.start();rg.game.run();t.join(5);rg.rec.close();rg.rec.stills.pop('_probe',None);rf.write_stills(rg.rec.stills,OUT)
if __name__=='__main__':main()
