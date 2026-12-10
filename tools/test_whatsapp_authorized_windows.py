"""Explicitly authorized real WhatsApp send/call acceptance. Never retries sends/calls."""
import argparse,json,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
from max_assistant.core import Store
from max_assistant.platform_windows import WindowsActions
from max_assistant.vision import WindowsVision
from max_assistant.whatsapp_search import open_saved_chat,send_saved_draft,call_saved_chat
from max_assistant.app_controls import request_controls


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--contact',required=True)
    parser.add_argument('--send-text',required=True)
    parser.add_argument('--voice-call',action='store_true')
    parser.add_argument('--inspect-only',action='store_true')
    parser.add_argument('--send-existing-draft',action='store_true')
    args=parser.parse_args()
    report={'send_attempts':0,'call_attempts':0,'automatic_retry':False}
    with tempfile.TemporaryDirectory(prefix='sweety-authorized-whatsapp-') as directory:
        store=Store(Path(directory));store.data['permissions'].update(apps=True,input=True,vision=True)
        actions=WindowsActions(store);vision=WindowsVision(ROOT/'windows/scripts')
        if args.inspect_only:
            from max_assistant.whatsapp_search import chat_header_matches
            target=actions.focus_app('WhatsApp',read_only=True,allow_multiple=True)
            actions.focus_app('WhatsApp',allow_multiple=True)
            frame,rect=vision.capture_target(actions)
            with frame:
                with frame.crop((0,0,frame.width,min(frame.height,200))) as top:screen=vision.ocr_image(top)
            print(json.dumps({'title':target['title'],'rect':rect,'header_matches':chat_header_matches(screen,args.contact,rect),'top_lines':[line.get('text',' '.join(word['text'] for word in line.get('words',[]))) for line in screen.get('lines',[])]}),flush=True)
            labels=['End call','Hang up','Cancel call',args.contact]
            print(json.dumps(request_controls(ROOT/'windows/scripts',target,'inspect',labels=labels)),flush=True)
            return
        try:
            if args.send_existing_draft:
                from max_assistant.whatsapp_search import PendingDraft,chat_header_matches,composer_proof,click_text
                from max_assistant.vision import exact_matches
                target=open_saved_chat(actions,vision,args.contact,return_target=True)
                frame,rect=vision.capture_target(actions)
                with frame:width,height=frame.size
                click_text(actions,vision,'Chats',(0,0,width*.30,height*.22))
                frame,rect=vision.capture_target(actions)
                with frame:screen=vision.ocr_image(frame)
                matches=[box for box in exact_matches(screen,args.send_text) if box[0]>=width*.23 and box[1]>=height*.85]
                if not chat_header_matches(screen,args.contact,rect) or len(matches)!=1:raise RuntimeError('Existing exact draft could not be verified; no typing/send performed')
                pending=PendingDraft(args.contact,args.send_text,target,rect,matches[0],composer_proof(vision,actions,rect,matches[0]))
            else:
                pending=open_saved_chat(actions,vision,args.contact,draft=args.send_text)
            report['draft_verified']=True
            report['send_attempts']=1
            result=send_saved_draft(actions,vision,pending)
            report['send_result']=result
            report['send_accepted']='Send action accept kiya' in result
        except Exception as error:report['send_error']=str(error)
        print(json.dumps(report),flush=True)
        if args.voice_call:
            try:
                # User explicitly authorized this CLI invocation for this contact.
                report['call_attempts']=1
                report['call_result']=call_saved_chat(actions,vision,args.contact,'voice',lambda _:True)
                report['call_button_pressed']=True
                time.sleep(2)
                target=actions.focus_app('WhatsApp',read_only=True,allow_multiple=True)
                labels=['End call','Hang up','Cancel call',args.contact]
                controls=request_controls(ROOT/'windows/scripts',target,'inspect',labels=labels)['controls']
                ends=[item for item in controls if item.get('activate') and item['name'].strip().casefold() in ('end call','hang up','cancel call')]
                named=any(args.contact.casefold() in item['name'].casefold() for item in controls)
                report['call_ui_verified']=len(ends)==1 and named
                if report['call_ui_verified']:
                    control=ends[0]
                    result=request_controls(ROOT/'windows/scripts',target,'activate',id=control['id'],name=control['name'],role=control['role'],labels=labels)
                    report['test_call_end_requested']=bool(result.get('input_sent'))
            except Exception as error:report['call_error']=str(error)
    (ROOT/'build/whatsapp-authorized-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':main()
