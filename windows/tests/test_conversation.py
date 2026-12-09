from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Store, parse_command
from max_assistant.conversation import AssistantAgent, Memory, validate_plan

class Conversation(unittest.TestCase):
    def test_whatsapp_open_karo_launches_directly_without_planner_or_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            model=Mock();agent=AssistantAgent(Store(Path(directory)),model)
            execute=Mock(return_value={'ok':True,'result':'WhatsApp launch requested'})
            approve=Mock(side_effect=AssertionError('No extra app-launch approval'))
            for source in ('desktop','gemini-live'):
                result=agent.run('whatsapp open karo',source,execute,approve,lambda:False,lambda _:None)
                self.assertTrue(result['ok']);self.assertEqual(execute.call_args.args[0].kind,'open_app')
                self.assertEqual(execute.call_args.args[0].args,{'app':'whatsapp'})
            model.chat.assert_not_called();approve.assert_not_called()

    def test_live_message_has_only_one_resolved_send_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            agent=AssistantAgent(Store(Path(directory)),Mock())
            execute=Mock(return_value={'ok':True,'result':'submitted'})
            plan_approval=Mock(return_value=False)
            result=agent.run('Open WhatsApp and send a hello message to Sample bro.', 'gemini-live',execute,plan_approval,lambda:False,lambda _:None)
            self.assertTrue(result['ok']);plan_approval.assert_not_called()
            action,preapproved=execute.call_args.args
            self.assertEqual(action.args,{'contact':'Sample bro','text':'hello'})
            self.assertFalse(preapproved)  # The executor still resolves/asks once for this exact send.

    def test_stop_during_model_reply_reports_cancel_without_socket_error(self):
        with tempfile.TemporaryDirectory() as directory:
            stopped = [False]
            model = Mock()
            def fail(*args, **kwargs):
                stopped[0] = True
                raise OSError(10054, 'Connection forcibly closed')
            model.chat.side_effect = fail
            agent = AssistantAgent(Store(Path(directory)), model)
            result = agent.run('Tum kaise ho?', 'desktop', Mock(), Mock(), lambda:stopped[0], lambda _:None)
            self.assertIn('cancelled', result['error'])
            self.assertNotIn('10054', result['error'])

    def test_combined_whatsapp_request_keeps_contact_and_exact_message(self):
        for text in ('WhatsApp khol ke Akshay ko hello bhej do', 'WhatsApp kholkar Akshay ko hello bhejo'):
            self.assertEqual(parse_command(text).args, {'contact':'Akshay', 'text':'hello'})

    def test_memory_persists_across_restart_and_sources_are_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(directory)
            memory.remember('desktop', 'My name is Rohan', 'Hello Rohan')
            memory.add_note('desktop', 'Likes Hindi')
            fresh = Memory(directory)
            self.assertEqual(fresh.history()[0]['content'], 'My name is Rohan')
            self.assertEqual(fresh.notes(), ['Likes Hindi'])
            self.assertEqual(fresh.history('phone:other'), [])
            fresh.clear()
            self.assertEqual(memory.history(), [])
            self.assertEqual(memory.notes(), [])

    def test_plan_validation_refuses_unknown_extra_or_wrong_arguments(self):
        for plan in ({'reply':'ok','actions':[{'kind':'exec','args':{}}]},
                     {'reply':'ok','actions':[{'kind':'open_app','args':{'app':'notepad','extra':'x'}}]},
                     {'reply':'ok','actions':[{'kind':'click','args':{'x':True,'y':3}}]},
                     {'reply':'ok','actions':[],'execute':True}):
            with self.subTest(plan=plan), self.assertRaises(ValueError): validate_plan(plan)

    def test_approval_refusal_and_failed_step_stop_all_remaining_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Mock()
            model.chat.return_value = {'reply':'Plan', 'actions':[
                {'kind':'mkdir','args':{'path':'notes'}}, {'kind':'write_file','args':{'path':'notes/x','text':'hello'}}]}
            agent = AssistantAgent(Store(Path(directory)), model)
            execute = Mock(return_value={'ok':False,'error':'first failed'})
            result = agent.run('Create my notes folder and write a note', 'desktop', execute, lambda _:False, lambda:False, lambda _:None)
            self.assertFalse(result['ok']); execute.assert_not_called()
            result = agent.run('Create my notes folder and write a note', 'desktop', execute, lambda _:True, lambda:False, lambda _:None)
            self.assertFalse(result['ok']); self.assertEqual(execute.call_count, 1)

    def test_stop_after_plan_and_chat_never_execute_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Mock()
            model.chat.return_value = {'reply':'Haan, kaise ho?', 'actions':[]}
            agent = AssistantAgent(Store(Path(directory)), model)
            execute = Mock()
            result = agent.run('hello kaise ho', 'desktop', execute, Mock(), lambda:False, lambda _:None)
            self.assertTrue(result['ok']); execute.assert_not_called()
            result = agent.run('hello kaise ho', 'desktop', execute, Mock(), lambda:True, lambda _:None)
            self.assertFalse(result['ok']); execute.assert_not_called()

    def test_explicit_note_is_local_without_model_and_memory_can_be_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Mock()
            store = Store(Path(directory)); agent = AssistantAgent(store, model)
            agent.run('yaad rakho mera naam Rohan hai', 'desktop', Mock(), Mock(), lambda:False, lambda _:None)
            self.assertEqual(agent.memory.notes(), ['mera naam Rohan hai']); model.chat.assert_not_called()
            store.data['memory_enabled'] = False
            agent.run('yaad rakho password secret', 'desktop', Mock(), Mock(), lambda:False, lambda _:None)
            self.assertEqual(len(agent.memory.notes()), 1)

if __name__ == '__main__': unittest.main()
