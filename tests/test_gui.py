"""Qt integration tests, using an isolated offscreen desktop and data directory."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import time
from datetime import date
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QPointF, QMimeData, QDateTime
from PySide6.QtGui import QDropEvent, QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel
from task_grove.app import Window, STYLE, MIME, TaskDialog, FineBranchesDialog, apply_theme, CARD_W
from task_grove.model import Forest

APP = QApplication.instance() or QApplication([])
APP.setOrganizationName('TaskGroveTests')
APP.setApplicationName('test-v2')
apply_theme(APP)


class GuiTests(unittest.TestCase):
    def test_small_completed_prefix(self):
        key=self.forest.add_lines('read',['检查细节'])[0]
        self.forest.complete(key)
        self.window.task_tabs.setCurrentIndex(4);APP.processEvents()
        rows=[self.window.ready_list.item(i).text() for i in range(self.window.ready_list.count())]
        self.assertTrue(any('✓ （小）'+self.forest.nodes['read']['title']+'：检查细节' in text for text in rows))

    def test_in_progress_edit_and_badge_coexist_with_today_and_priority(self):
        self.forest.edit('readlog',priority=True,planned_for=date.today().isoformat())
        dialog=TaskDialog(self.window,'编辑任务',self.forest.nodes['readlog'])
        dialog.in_progress.setChecked(True)
        self.forest.edit('readlog',**dialog.values());self.window.refresh();APP.processEvents()
        self.window.task_tabs.setCurrentIndex(1);APP.processEvents()
        self.assertIn('readlog',self.window.view.today_keys)
        self.assertTrue(self.window.findChildren(QLabel,'inProgress'))
        self.assertTrue(self.window.findChildren(QLabel,'priority'))
        reopened=TaskDialog(self.window,'编辑任务',self.forest.nodes['readlog'])
        self.assertTrue(reopened.in_progress.isChecked())
        reopened.in_progress.setChecked(False);self.forest.edit('readlog',**reopened.values());self.window.refresh();APP.processEvents()
        active=[self.window.ready_list.itemWidget(self.window.ready_list.item(i)) for i in range(self.window.ready_list.count())]
        self.assertFalse(any(w.findChildren(QLabel,'inProgress') for w in active if w is not None))

    def test_today_highlights_and_later_tab_order(self):
        self.forest.edit('readlog',priority=True,planned_for='')
        self.window.refresh()
        self.assertEqual([self.window.task_tabs.tabText(i) for i in range(5)],['今日预计完成','正在完成','已定时任务','非今日优先','已完成'])
        self.window.task_tabs.setCurrentIndex(3)
        self.assertTrue(any(key=='readlog' for _,key in self.forest.priority_later()))
        self.forest.edit('readlog',planned_for=date.today().isoformat())
        self.window.refresh()
        self.assertIn('readlog',self.window.view.today_keys)
        self.assertFalse(any(key=='readlog' for _,key in self.forest.priority_later()))

    def test_bottom_resize_and_completed_tab(self):
        self.window.bottom_splitter.setSizes([180,300]);APP.processEvents()
        self.assertGreater(self.window.ready_list.height(),150)
        self.forest.complete('readlog')
        self.window.task_tabs.setCurrentIndex(4);APP.processEvents()
        texts=[self.window.ready_list.item(i).text() for i in range(self.window.ready_list.count())]
        self.assertTrue(any('✓' in text for text in texts))
        self.assertFalse(self.window.time_filter.isVisible())

    def test_empty_space_drop_chooses_nearest_valid_node(self):
        view=self.window.view;card=view.cards['life']
        mime=QMimeData();mime.setData(MIME,b'readlog')
        pos=view.mapFromScene(card.pos()+QPointF(CARD_W+18,40))
        event=QDropEvent(QPointF(pos),Qt.DropAction.MoveAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
        self.assertEqual(view.locate_drop(event),('readlog','life','child'))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.forest = Forest(Path(self.tmp.name) / 'tasks.json')
        self.forest.seed_example()
        self.window = Window(self.forest, tray_enabled=False)
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.timer.stop()
        self.window.quitting = True
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def click_card(self, key, x, y):
        self.window.locate(key)
        card = self.window.view.cards[key]
        pos = self.window.view.mapFromScene(card.pos() + QPointF(x, y))
        with patch.object(self.window, 'add_menu') as menu:
            QTest.mouseClick(self.window.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            self.last_menu_calls = menu.call_args_list
        APP.processEvents()

    def test_text_selects_and_checkbox_completes_with_undo(self):
        self.click_card('read', 70, 30)
        self.assertIn('read', self.forest.nodes)
        self.assertEqual(self.window.selected_node, 'read')
        self.assertEqual(self.last_menu_calls[0].args[0], 'read')
        self.click_card('read', 22, 30)
        self.assertNotIn('read', self.forest.nodes)
        self.assertIn('note', self.forest.nodes['learn']['children'])
        self.window.perform(self.forest.undo)
        APP.processEvents()
        self.assertIn('read', self.window.view.cards)

    def test_right_click_opens_edit_directly(self):
        self.window.locate('read')
        card = self.window.view.cards['read']
        pos = self.window.view.mapFromScene(card.pos() + QPointF(80, 35))
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos)
        with patch.object(self.window, 'edit_task') as edit:
            QApplication.sendEvent(self.window.view.viewport(), event)
            edit.assert_called_once_with('read')

    def test_all_trees_start_collapsed_but_category_shows_steps(self):
        self.assertEqual(set(self.window.view.cards), set(self.forest.data['roots']))
        self.window.toggle_branch('learn')
        APP.processEvents()
        self.assertIn('read', self.window.view.cards)
        self.window.locate('note')
        self.assertIn('note', self.window.view.cards)
        self.window.categories.setCurrentRow(0)
        APP.processEvents()
        self.assertEqual(set(self.window.view.cards), set(self.forest.data['roots']))

    def test_scheduled_list_includes_deep_nodes_across_categories(self):
        self.forest.edit('note', due_at=time.time() + 500)
        self.window.locate('water')
        self.window.task_tabs.setCurrentIndex(2)
        self.window.refresh_bottom()
        self.assertIn('2 项', self.window.ready_label.text())
        self.assertEqual(self.window.ready_list.count(), 2)

    def test_drop_changes_parent_and_saves(self):
        view = self.window.view
        mime = QMimeData()
        mime.setData(MIME, b'readlog')
        card = view.cards['life']
        pos = view.mapFromScene(card.pos() + QPointF(80, 40))
        drop = QDropEvent(QPointF(pos), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        view.dropEvent(drop)
        self.assertTrue(drop.isAccepted())
        APP.processEvents()
        self.assertEqual(self.forest.parent('readlog'), 'life')
        self.assertEqual(Forest(self.forest.path).data, self.forest.data)

    def test_sidebar_drop_moves_whole_subtree(self):
        sidebar = self.window.categories
        mime = QMimeData()
        mime.setData(MIME, b'read')
        item = next(sidebar.item(i) for i in range(sidebar.count()) if sidebar.item(i).data(Qt.ItemDataRole.UserRole) == 'life')
        pos = sidebar.visualItemRect(item).center()
        drop = QDropEvent(QPointF(pos), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        sidebar.dropEvent(drop)
        APP.processEvents()
        self.assertEqual(self.forest.category('note'), 'life')

    def test_search_reveals_collapsed_ancestor(self):
        self.forest.edit('learn', collapsed=True)
        self.window.refresh()
        self.window.search.setText('写下一个理解')
        APP.processEvents()
        self.assertIn('note', self.window.view.cards)

    def test_dialog_schedule_can_be_set_and_cleared_without_rounding_unchanged_time(self):
        original = time.time() + 3600.123
        node = dict(title='测试', start_at=original, due_at=0)
        dialog = TaskDialog(self.window, '编辑', node)
        self.assertEqual(dialog.values()['start_at'], original)
        enabled, editor = dialog.time_inputs['due_at']
        enabled.setChecked(True)
        editor.setDateTime(QDateTime.fromSecsSinceEpoch(int(original + 60)))
        self.assertEqual(dialog.values()['due_at'], int(original + 60))
        dialog.time_inputs['start_at'][0].setChecked(False)
        self.assertEqual(dialog.values()['start_at'], 0)

    def test_new_category_and_reveal_preserve_maximized_window(self):
        self.window.showMaximized()
        APP.processEvents()
        with patch.object(TaskDialog, 'exec', return_value=QDialog.DialogCode.Rejected):
            self.window.new_category()
        self.window.reveal()
        APP.processEvents()
        self.assertTrue(self.window.isMaximized())

    def test_tick_delivers_reminders_once_without_removing_tasks(self):
        self.forest.edit('run', start_at=time.time() + 500)
        with patch.object(self.window, 'notify') as notify:
            self.window.tick()
            count = notify.call_count
            self.assertGreater(count, 0)
            self.window.tick()
            self.assertEqual(notify.call_count, count)
        self.assertIn('run', self.forest.nodes)

    def test_inbox_edit_dialog_cannot_rename_or_delete_root(self):
        dialog = TaskDialog(self.window, '编辑', self.forest.nodes[self.forest.inbox], category=True, inbox=True)
        self.assertTrue(dialog.name.isReadOnly())

    def test_fine_branch_text_selects_and_checkbox_completes(self):
        key = self.forest.add_lines('read', ['检查资料'])[0]
        self.window.refresh()
        self.click_card(key, 70, 16)
        self.assertIn(key, self.forest.nodes)
        self.assertTrue(self.window.view.cards[key].line)
        self.click_card(key, 22, 17)
        self.assertNotIn(key, self.forest.nodes)

    def test_batch_dialog_adds_parallel_lines_to_selected_mother(self):
        def accept(dialog):
            dialog.tasks.setPlainText('准备数据\n检查输出\n记录结果')
            return QDialog.DialogCode.Accepted
        with patch.object(FineBranchesDialog, 'exec', accept):
            self.window.add_fine_branches('read')
        APP.processEvents()
        self.assertEqual(self.forest.nodes['read']['children'], ['note'])
        added = self.forest.nodes['read']['details']
        self.assertEqual([self.forest.nodes[key]['title'] for key in added], ['准备数据', '检查输出', '记录结果'])
        self.assertTrue(all(self.window.view.cards[key].line for key in added))
        self.assertEqual(self.window.selected, 'learn')
        self.forest.undo()
        self.assertEqual(self.forest.nodes['read']['children'], ['note'])

    def test_line_can_be_edited_as_a_card_and_dragged_to_a_category(self):
        key = self.forest.add_lines('read', ['检查资料'])[0]
        dialog = TaskDialog(self.window, '编辑', self.forest.nodes[key])
        self.assertEqual(dialog.values()['presentation'], 'line')
        dialog.presentation.setCurrentIndex(0)
        self.assertEqual(dialog.values()['presentation'], 'card')
        self.window.locate(key)
        self.window.selected = None
        self.window.refresh()
        view = self.window.view
        mime = QMimeData()
        mime.setData(MIME, key.encode())
        root = view.cards['life']
        pos = view.mapFromScene(root.pos() + QPointF(80, 40))
        drop = QDropEvent(QPointF(pos), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        view.dropEvent(drop)
        APP.processEvents()
        self.assertTrue(drop.isAccepted())
        self.assertEqual(self.forest.parent(key), 'life')

    def test_details_draw_next_to_owner_while_following_step_stays_on_main_line(self):
        key = self.forest.add_lines('read', ['当前步骤细节'])[0]
        self.window.locate(key)
        owner = self.window.view.cards['read']
        detail = self.window.view.cards[key]
        following = self.window.view.cards['note']
        self.assertGreater(detail.y(), owner.y() + owner.height)
        self.assertLess(detail.x(), following.x())
        self.assertAlmostEqual(owner.y()+owner.anchor_y, following.y()+following.anchor_y)

    def test_today_tab_is_default_and_priority_tasks_are_first(self):
        self.assertEqual(self.window.task_tabs.currentIndex(), 0)
        self.assertFalse(self.window.time_filter.isVisible())
        self.forest.edit('read', planned_for=date.today().isoformat(), priority=True)
        self.window.refresh()
        row = self.window.ready_list.itemWidget(self.window.ready_list.item(0))
        labels = [label.text() for label in row.findChildren(QLabel)]
        self.assertIn('★ 优先', labels)
        self.assertIn(self.forest.nodes['read']['title'], labels)
        self.window.task_tabs.setCurrentIndex(2)
        self.assertTrue(self.window.time_filter.isVisible())

    def test_editor_saves_today_and_priority_flags(self):
        dialog = TaskDialog(self.window, '编辑', self.forest.nodes['read'])
        dialog.plan_today.setChecked(True)
        dialog.priority.setChecked(True)
        self.assertEqual(dialog.values()['planned_for'], date.today().isoformat())
        self.assertTrue(dialog.values()['priority'])
        dialog.plan_today.setChecked(False)
        self.assertEqual(dialog.values()['planned_for'], '')

    def test_editing_title_keeps_original_carried_plan_date(self):
        node = dict(title='未完成任务', planned_for='2026-01-01', priority=True)
        dialog = TaskDialog(self.window, '编辑', node)
        dialog.name.setText('改名后继续处理')
        self.assertEqual(dialog.values()['planned_for'], '2026-01-01')
        self.assertTrue(dialog.values()['priority'])


if __name__ == '__main__':
    unittest.main()
