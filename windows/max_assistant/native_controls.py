"""Isolated Windows UIA3 worker, including legacy accessible editors and owned dialogs."""
import ctypes,hashlib,json,re,sys,threading,os,time
from ctypes import wintypes as w
import comtypes.client
try:from comtypes.gen import UIAutomationClient as uia
except ImportError:uia=comtypes.client.GetModule('UIAutomationCore.dll')


def engine():return comtypes.client.CreateObject(uia.CUIAutomation,interface=uia.IUIAutomation)


def pattern(element,number,interface):
    try:return element.GetCurrentPattern(number).QueryInterface(interface)
    except (comtypes.COMError,AttributeError,ValueError):return None


def execute(request,state=None):
    attempted=False
    def begin_input():
        nonlocal attempted
        if state is not None:
            with state['lock']:
                if state.get('cancelled'):raise RuntimeError('Control request cancelled before input')
                state['attempted']=True
        attempted=True
    try:
        client=engine();selected=int(request['hwnd'])
        user=ctypes.WinDLL('user32');user.GetLastActivePopup.argtypes=[w.HWND];user.GetLastActivePopup.restype=w.HWND
        user.GetWindow.argtypes=[w.HWND,w.UINT];user.GetWindow.restype=w.HWND
        user.IsWindowVisible.argtypes=[w.HWND]
        user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
        root_pid=w.DWORD();user.GetWindowThreadProcessId(selected,ctypes.byref(root_pid))
        if root_pid.value!=int(request['pid']):raise RuntimeError('App window identity changed')
        popup=user.GetLastActivePopup(request['hwnd']);owner=popup
        if popup and popup!=request['hwnd'] and user.IsWindowVisible(popup):
            for _ in range(16):
                owner=user.GetWindow(owner,4)
                if not owner:break
                if owner==request['hwnd']:
                    dialog_pid=w.DWORD();user.GetWindowThreadProcessId(popup,ctypes.byref(dialog_pid))
                    if dialog_pid.value==int(request['pid']):selected=int(popup)
                    break
        root=client.ElementFromHandle(selected)
        if root.CurrentProcessId!=int(request['pid']):raise RuntimeError('App control window identity changed')
        labels=request.get('labels')
        condition=client.CreateTrueCondition()
        if labels is not None:
            if not isinstance(labels,list) or not 1<=len(labels)<=12 or any(not isinstance(label,str) or not label or len(label)>150 for label in labels):raise ValueError('Invalid control label filter')
            condition=client.CreatePropertyCondition(30005,labels[0])
            for label in labels[1:]:condition=client.CreateOrCondition(condition,client.CreatePropertyCondition(30005,label))
        elements=root.FindAll(4,condition)
        if elements.Length>5000:raise RuntimeError('App control tree too large')
        records=[];seen=set();items=[dict(id='window.'+'.'.join(map(str,root.GetRuntimeId())),name=root.CurrentName,role='Window',activate=False,edit=False)]
        roles={50000:'Button',50002:'CheckBox',50004:'Edit',50005:'Hyperlink',50007:'ListItem',50011:'MenuItem',50013:'RadioButton',50020:'Text',50030:'Document',50032:'Window',50033:'Pane'}
        arithmetic={'Zero','One','Two','Three','Four','Five','Six','Seven','Eight','Nine','Plus','Minus','Multiply by','Divide by','Equals','Decimal separator','Clear','Clear entry','Backspace'}
        processes={}
        for index in range(elements.Length):
            element=elements.GetElement(index)
            try:
                if element.CurrentIsOffscreen or not element.CurrentIsControlElement or not element.CurrentIsEnabled or element.CurrentIsPassword:continue
                name=element.CurrentName or '';role=roles.get(element.CurrentControlType,'Control')
                identity='.'.join(map(str,element.GetRuntimeId()))
                if identity in seen:continue
                seen.add(identity)
                if request.get('calculator') and not ((role=='Button' and name in arithmetic) or (role=='Text' and re.fullmatch(r'Display is [-+0-9,.Ee ]+',name))):continue
                legacy=None;old_edit=old_invoke=False
                if role not in ('Text','Window'):
                    legacy=pattern(element,10018,uia.IUIAutomationLegacyIAccessiblePattern)
                    if legacy:
                        try:
                            if legacy.CurrentState&0x20000000:continue
                            if not name:name=legacy.CurrentName or ''
                            old_edit=bool(legacy.CurrentRole==42 and not legacy.CurrentState&0x40)
                            old_invoke=bool(legacy.CurrentRole in (12,30,43,44,45) and legacy.CurrentDefaultAction)
                        except comtypes.COMError:legacy=None
                if old_edit:role='Edit'
                elif old_invoke and role in ('Pane','Control'):role='Button'
                value=pattern(element,10002,uia.IUIAutomationValuePattern)
                can_set=bool((role in ('Edit','Document') and value and not value.CurrentIsReadOnly) or old_edit)
                if value and value.CurrentIsReadOnly:can_set=False;old_edit=False
                invoke=pattern(element,10000,uia.IUIAutomationInvokePattern)
                toggle=pattern(element,10015,uia.IUIAutomationTogglePattern)
                expand=pattern(element,10005,uia.IUIAutomationExpandCollapsePattern)
                select=pattern(element,10010,uia.IUIAutomationSelectionItemPattern)
                if request.get('calculator'):
                    import psutil
                    pid=element.CurrentProcessId
                    if pid not in processes:
                        try:processes[pid]=bool(re.match(r'^[a-z]:\\program files\\windowsapps\\microsoft\.windowscalculator_[^\\]+\\calculatorapp\.exe$',psutil.Process(pid).exe(),re.I))
                        except psutil.Error:processes[pid]=False
                    if not processes[pid] or not ((role=='Button' and name in arithmetic) or (role=='Text' and re.fullmatch(r'Display is [-+0-9,.Ee ]+',name))):continue
                    if request['mode']!='inspect' and (request['mode']!='activate' or role!='Button' or name not in arithmetic):continue
                if not name and can_set:name=element.CurrentAutomationId or ''
                if not name and not can_set:continue
                record=dict(id=identity,name=name,role=role,activate=bool(invoke or toggle or expand or select or old_invoke),edit=can_set,automation_id=element.CurrentAutomationId or '')
                if can_set:
                    current=(value.CurrentValue if value and not value.CurrentIsReadOnly else legacy.CurrentValue) or ''
                    record['value_digest']=hashlib.sha256(current.encode('utf-8')).hexdigest()
                records.append((record,element,value,invoke,toggle,expand,select,legacy,old_edit,old_invoke))
                items.append(record)
                if len(items)>=100:break
            except comtypes.COMError:continue
        if request['mode']=='inspect':return {'controls':items}
        matches=[row for row in records if row[0]['id']==request.get('id') and row[0]['name']==request.get('name') and row[0]['role']==request.get('role')]
        if len(matches)!=1:raise RuntimeError('Control changed since observation; no input sent')
        record,element,value,invoke,toggle,expand,select,legacy,old_edit,old_invoke=matches[0]
        if request['mode']=='set':
            if not record['edit']:raise RuntimeError('Control is not editable')
            setter=value if value and not value.CurrentIsReadOnly else legacy if old_edit else None
            if setter is None:raise RuntimeError('Editable value provider unavailable')
            begin_input();setter.SetValue(request['text'])
            return {'verified':setter.CurrentValue==request['text']}
        if request['mode']!='activate' or not record['activate']:raise RuntimeError('Control is not activatable')
        begin_input()
        if invoke:invoke.Invoke()
        elif expand:expand.Collapse() if expand.CurrentExpandCollapseState==1 else expand.Expand()
        elif toggle:toggle.Toggle()
        elif select:select.Select()
        elif old_invoke:legacy.DoDefaultAction()
        return {'sent':True}
    except Exception as error:return {'failed':True,'input_attempted':attempted,'error':str(error)[:600]}


def main():
    def pipe(stream,number,mode):
        if stream is not None:return stream.buffer
        import msvcrt
        kernel=ctypes.WinDLL('kernel32');kernel.GetStdHandle.argtypes=[w.DWORD];kernel.GetStdHandle.restype=w.HANDLE
        handle=kernel.GetStdHandle(number&0xffffffff)
        if not handle or handle==ctypes.c_void_p(-1).value:raise RuntimeError('Control worker pipe unavailable')
        return os.fdopen(msvcrt.open_osfhandle(handle,os.O_BINARY|(os.O_RDONLY if mode=='rb' else os.O_WRONLY)),mode)
    source=pipe(sys.stdin,-10,'rb');destination=pipe(sys.stdout,-11,'wb')
    request=json.loads(source.read().decode('utf-8'))
    state={'lock':threading.Lock(),'attempted':False,'cancelled':False}
    def operation():
        comtypes.CoInitializeEx(0)
        try:state['result']=execute(request,state)
        finally:comtypes.CoUninitialize()
    thread=threading.Thread(target=operation,daemon=True);thread.start()
    deadline=time.monotonic()+10;dispatched_at=None
    while thread.is_alive() and 'result' not in state:
        now=time.monotonic()
        if state['attempted']:
            if dispatched_at is None:dispatched_at=now
            if now-dispatched_at>=2:break
        elif now>=deadline:break
        thread.join(.025)
    if 'result' in state:result=state['result']
    else:
        with state['lock']:
            state['cancelled']=True
            result=({'sent':True,'input_pending':True,'verified':False} if state['attempted'] else
                    {'failed':True,'input_attempted':False,'error':'Control provider did not respond before input'})
    destination.write((json.dumps(result,ensure_ascii=True)+'\n').encode('utf-8'));destination.flush()
    if thread.is_alive():
        thread.join(60)
        if thread.is_alive():os._exit(0)


if __name__=='__main__':main()
