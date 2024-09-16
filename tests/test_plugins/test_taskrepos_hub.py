import unittest

import mock
from plugins.hub import taskrepos_hub

import koji
import kojihub

QP = kojihub.QueryProcessor


class TestTaskrepos(unittest.TestCase):
    def getQuery(self, *args, **kwargs):
        query = QP(*args, **kwargs)
        query.executeOne = self.query_executeone
        self.queries.append(query)
        return query

    def setUp(self):
        self._dml = mock.patch('kojihub.db._dml').start()
        self.context = mock.patch('plugins.hub.taskrepos_hub.context').start()
        self.context.session.assertPerm = mock.MagicMock()
        kojihub.make_task = mock.MagicMock()
        kojihub.make_task.return_value = 1
        self.QueryProcessor = mock.patch('kojihub.kojihub.QueryProcessor',
                                         side_effect=self.getQuery).start()
        self.queries = []
        self.query_executeone = mock.MagicMock()

    def tearDown(self):
        mock.patch.stopall()

    def test_valid(self):
        self.query_executeone.return_value = {'method': 'build', 'state': 2}
        taskrepos_hub.taskrepos('cbtype', 'test', attribute='state', info={'id': 111})
        kojihub.make_task.assert_called_once_with('taskrepos', [111, True])
        self.assertEqual(len(self.queries), 1)

    def test_attribute_not_state(self):
        self.query_executeone.return_value = {'method': 'build', 'state': 2}
        taskrepos_hub.taskrepos('cbtype', 'test', attribute='test', info={'id': 111})
        kojihub.make_task.assert_not_called()
        self.assertEqual(len(self.queries), 0)

    def test_task_not_build(self):
        self.query_executeone.return_value = {'method': 'buildArch', 'state': 2}
        taskrepos_hub.taskrepos('cbtype', 'test', attribute='state', info={'id': 111})
        kojihub.make_task.assert_not_called()
        self.assertEqual(len(self.queries), 1)

    def test_task_not_closed(self):
        self.query_executeone.return_value = {'method': 'build', 'state': 1}
        taskrepos_hub.taskrepos('cbtype', 'test', attribute='state', info={'id': 111})
        kojihub.make_task.assert_not_called()
        self.assertEqual(len(self.queries), 1)


class TestTaskRepoDone(unittest.TestCase):
    def setUp(self):
        self.maxDiff = None
        self.context = mock.patch('plugins.hub.taskrepos_hub.context').start()
        self.context.session.assertPerm = mock.MagicMock()
        self.pathinfo_work = mock.patch('koji.pathinfo.work').start()
        koji.pathinfo.topdir = 'topdir'
        self.os_symlink = mock.patch('os.symlink').start()

    def tearDown(self):
        mock.patch.stopall()

    @mock.patch("koji.util.rmtree")
    @mock.patch('shutil.move')
    @mock.patch('koji.ensuredir')
    @mock.patch('os.mkdir')
    @mock.patch('os.path.exists')
    @mock.patch('os.path.isdir')
    def test_valid_with_task_link(self, mock_isdir, mock_exists, mock_mkdir, ensuredir,
                                  shutil_move, rmtree):
        mock_exists.side_effect = [True, False, False]
        mock_isdir.return_value = True
        self.pathinfo_work.return_value = '/'
        rv = taskrepos_hub.taskRepoDone(123, [['repo/dir/nvr/1.1/upload_path_1', 'fn_1']],
                                        'repo/dir/nvr/1.1', 'https://topurl.com', True)
        self.assertEqual(rv, (
            ['https://topurl.com/repos-tasks/repo/dir/nvr/1.1/upload_path_1/fn_1'],
            'topdir/repos-tasks/repo/dir/nvr/1.1', None))

    @mock.patch("koji.util.rmtree")
    @mock.patch('shutil.move')
    @mock.patch('koji.ensuredir')
    @mock.patch('os.mkdir')
    @mock.patch('os.path.exists')
    @mock.patch('os.path.isdir')
    def test_valid_without_task_link(self, mock_isdir, mock_exists, mock_mkdir, ensuredir,
                                     shutil_move, rmtree):
        mock_exists.side_effect = [True, False, False]
        mock_isdir.return_value = True
        self.pathinfo_work.return_value = '/'
        rv = taskrepos_hub.taskRepoDone(123, [['repo/dir/nvr/1.1/upload_path_1', 'fn_1']],
                                        'repo/dir/nvr/1.1', 'https://topurl.com', False)
        self.assertEqual(rv, (
            ['https://topurl.com/repos-tasks/tasks/123/123/upload_path_1/fn_1'],
            'topdir/repos-tasks/tasks/123/123', None))

    @mock.patch('koji.ensuredir')
    @mock.patch('os.path.exists')
    def test_uploaded_file_missing(self, mock_exists, ensuredir):
        mock_exists.return_value = False
        self.pathinfo_work.return_value = '/'
        with self.assertRaises(koji.GenericError) as ex:
            taskrepos_hub.taskRepoDone(123, [['repo/dir/nvr/1.1/upload_path_1', 'fn_1']],
                                       'repo/dir/nvr/1.1', 'https://topurl.com', True)
        self.assertEqual(str(ex.exception),
                         "uploaded file missing: /repo/dir/nvr/1.1/upload_path_1/fn_1")


class TestTaskReposNotifications(unittest.TestCase):
    def setUp(self):
        self.context = mock.patch('plugins.hub.taskrepos_hub.context').start()
        self.context.session.assertPerm = mock.MagicMock()
        kojihub.make_task = mock.MagicMock()
        kojihub.make_task.return_value = 1
        self.context.opts = {'EmailDomain': 'testdomain.com'}

    def tearDown(self):
        mock.patch.stopall()

    def test_taskrepoNotification(self):
        self.context.opts['DisableNotifications'] = False
        taskrepos_hub.taskRepoNotifications(123, {'owner': 'testuser', 'task_id': 112})
        kojihub.make_task.assert_called_once_with(
            'taskRepoNotifications',
            [
                'testuser@testdomain.com',
                {'owner': 'testuser', 'task_id': 123}
            ],
        )

    def test_taskrepoNotification_disabled(self):
        self.context.opts['DisableNotifications'] = True
        taskrepos_hub.taskRepoNotifications(123, {'owner': 'testuser', 'task_id': 112})
        kojihub.make_task.assert_not_called()
