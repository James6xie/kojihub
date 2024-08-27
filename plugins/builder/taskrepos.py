# kojid plugin

import os
import smtplib
import subprocess

import six

import koji
from koji.tasks import BaseTaskHandler
from koji.util import joinpath


__all__ = ('TaskReposTask', 'taskRepoNotifications')

CONFIG_FILE = '/etc/kojid/plugins/taskrepos.conf'
config = None


def read_config():
    global config
    cp = koji.read_config_files(CONFIG_FILE)
    config = {
        'repo_lifetime': 14,  # days
        'ticketlink': '',
        'sourcecodelink': '',
        'email_template': '',
    }

    # expire repos in days
    if cp.has_option('taskrepos', 'expire_repos'):
        config['repo_lifetime'] = cp.getint('taskrepos', 'expire_repos')

    if cp.has_option('taskrepos', 'ticketlink'):
        config['ticketlink'] = cp.get('taskrepos', 'ticketlink')

    if cp.has_option('taskrepos', 'sourcecodelink'):
        config['sourcecodelink'] = cp.get('taskrepos', 'sourcecodelink')

    if cp.has_option('taskrepos', 'email_template'):
        config['email_template'] = cp.get('taskrepos', 'email_template')


class TaskReposTask(BaseTaskHandler):

    Methods = ['taskrepos']
    _taskWeight = 2.0

    def gen_repodata(self, rpmdir):
        koji.ensuredir(rpmdir)
        cmd = [
            '/usr/bin/createrepo_c',
            '--database',
            '--outputdir=%s' % rpmdir,
            '--checksum=sha256',
            '--general-compress-type=gz',
            '--pkglist=pkglist',
            '--location-prefix=""',
            '.',
        ]
        self.logger.debug('Running: %s' % " ".join(cmd))

        proc = subprocess.run(cmd, cwd=rpmdir, capture_output=True)
        self.logger.debug(proc.stdout.decode())
        if proc.stderr:
            self.logger.debug(proc.stderr.decode())
        proc.check_returncode()

    def merge_arch_repo(self, arch, repodir, srcdir):
        archdir = joinpath(repodir, arch)
        self.logger.debug('Creating %s repo under %s' % (arch, archdir))
        koji.ensuredir(archdir)
        cmd = [
            '/usr/bin/mergerepo_c',
            '--koji',
            '--database',
            '--outputdir=%s' % archdir,
            '--archlist=%s,noarch,src' % arch,
            '--compress-type=gz',
        ]
        for srcrepo in os.listdir(srcdir):
            cmd.append('--repo=%s' % srcrepo)
        self.logger.debug('Running: %s' " ".join(cmd))
        proc = subprocess.run(cmd, cwd=srcdir, capture_output=True)
        self.logger.debug(proc.stdout.decode())
        if proc.stderr:
            self.logger.debug(proc.stderr.decode())
        proc.check_returncode()

    def build_arches(self, rpms):
        arches = set()
        for rpm in rpms:
            if isinstance(rpm, str):
                rpm = koji.parse_NVRA(os.path.basename(rpm))
            if rpm['arch'] == 'src':
                continue
            arches.add(rpm['arch'])
        return arches

    def create_pkg_list(self, rpms, repodir):
        remote_pi = koji.PathInfo(topdir='')
        dest_dirs = []
        pkglist = []
        for rpm in rpms:
            url = joinpath(remote_pi.work(), rpm)
            url = f'toplink{url}'
            arch = rpm.split('.')[-2]
            dest = joinpath(repodir, arch)
            if dest not in dest_dirs:
                dest_dirs.append(dest)
            pkglist.append(url)
        for dest_dir in dest_dirs:
            os.makedirs(dest_dir, exist_ok=True)
            os.symlink(koji.pathinfo.topdir, joinpath(dest_dir, 'toplink'))
            with open(joinpath(dest_dir, 'pkglist'), 'w') as dd:
                for pkg in pkglist:
                    dd.write(f'{pkg}\n')
                    self.logger.info('PkgLINE %s' % pkg)
        return dest_dirs

    def create_repos(self, tasksinfo):
        if len(tasksinfo) != 0:
            builds = self.session.listBuilds(taskID=tasksinfo[0]['parent'])
            if builds:
                repotype = 'official'
            else:
                repotype = 'scratch'
        info = None
        rpms = []
        results = {
            'rpms': [],
            'srpms': [],
        }
        for taskinfo in tasksinfo:
            task_result = self.session.getTaskResult(taskinfo['id'])
            results['rpms'].extend(task_result['rpms'])
            results['srpms'].extend(task_result['srpms'])
        if results['srpms'] != []:
            srpm = results['srpms'][0]
            srpmname = os.path.basename(results['srpms'][0])
            info = koji.parse_NVRA(srpmname)
        if info is None:
            raise koji.GenericError("SRPM is missing.")
        if results['rpms'] != []:
            rpms.extend(results['rpms'])
        repodir = joinpath(self.workdir, info['name'], info['version'], info['release'])
        repodir_nvr = joinpath(repotype, info['name'], info['version'], info['release'])
        nvr = '%s-%s-%s' % (info['name'], info['version'], info['release'])

        koji.ensuredir(repodir)

        self.create_pkg_list(rpms, repodir)
        rpms.append(srpm)
        for arch in self.build_arches(rpms):
            self.gen_repodata(joinpath(repodir, arch))
        for arch in self.build_arches(rpms):
            self.merge_arch_repo(arch, repodir, repodir)
        return repodir, repodir_nvr, nvr

    def write_repo_file(self, taskinfo, buildarch_subtasks, repodir, nvr):
        if len(taskinfo['request']) > 2:
            for tr in taskinfo['request']:
                if isinstance(tr, dict):
                    scratch = tr.get('scratch', False)
        else:
            scratch = False
        baseurl = joinpath(self.options.topurl, 'repos-tasks', 'tasks', str(self.id % 10000),
                           str(self.id))
        baseurls = []
        for subtaskinfo in buildarch_subtasks:
            if 'noarch' == subtaskinfo["label"]:
                baseurls.append('%s/noarch/' % baseurl)
            else:
                baseurls.append('%s/%s/' % (baseurl, '$basearch'))
        repo_file_name = nvr
        repo_name = 'brew-task-repo-%s' % nvr.replace('+', '_')
        build = 'build'
        if scratch:
            repo_file_name += '-scratch'
            repo_name += '-scratch'
            build = 'scratch build'
        repo_file_name += '.repo'
        repo_file = '%s/%s' % (repodir, repo_file_name)

        with koji._open_text_file(repo_file, 'w') as repo_fd:
            for baseurl in baseurls:
                repo_fd.write(
                    """[%s]
name=Repo for Brew %s of %s
enabled=1
gpgcheck=0
baseurl=%s
module_hotfixes=1
""" % (repo_name, build, nvr, baseurl)
                )
        self.logger.debug('Wrote repo file to %s' % repo_file)
        return baseurl

    def upload_repo(self, repodir):
        repo_files = []
        repos = []
        repopath_part = '/'.join(repodir.split('/')[-4:])
        for dirpath, dirs, files in os.walk(repodir):
            relrepodir = os.path.relpath(dirpath, repodir)
            for filename in files:
                path = "%s/%s" % (dirpath, filename)
                if os.path.islink(path):
                    continue
                relpath = "%s/%s" % (relrepodir, filename)
                localpath = '%s/%s' % (repodir, relpath)
                reldir = os.path.dirname(relpath)
                if reldir:
                    uploadpath = "%s/%s" % (repopath_part, reldir)
                    fn = os.path.basename(relpath)
                else:
                    uploadpath = repopath_part
                    fn = relpath
                self.session.uploadWrapper(localpath, uploadpath, fn)
                repos.append([uploadpath, fn])
                repo_files.append(relpath)
        return repo_files, repos, repopath_part

    def handler(self, task_id, task_link=False):
        read_config()
        data = {}
        if not isinstance(task_id, int):
            task_id = int(task_id)
        taskinfo = self.session.getTaskInfo(task_id, request=True)
        policy_data = {
            'user_id': taskinfo['owner'],
        }
        self.session.host.assertPolicy('taskrepos', policy_data)
        if not taskinfo:
            raise koji.BuildError('Invalid task ID: %s' % task_id)
        if taskinfo['method'] != 'build':
            raise koji.BuildError('%s is not a build task' % task_id)
        if taskinfo['state'] != 2:
            raise koji.BuildError('task %s has not completed successfully' % taskinfo['id'])
        buildarch_subtasks = [subtask for subtask in self.session.getTaskChildren(task_id)
                              if subtask['method'] == 'buildArch']
        repodir, repodir_nvr, data['nvr'] = self.create_repos(buildarch_subtasks)
        self.logger.debug('Repos for task %s created under %s' % (task_id, repodir))
        data['baseurl'] = self.write_repo_file(taskinfo, buildarch_subtasks, repodir, data['nvr'])
        repo_files, repos, repopath_part = self.upload_repo(repodir)
        data['owner'] = self.session.getUser(taskinfo['owner'])['name']
        data['repo_urls'], uploadpath, data['old_repodir'] = self.session.host.taskRepoDone(
            self.id, repos, repodir_nvr, self.options.topurl, task_link)
        data['repodir'] = joinpath(koji.pathinfo.topdir, 'repos-tasks', repodir_nvr)
        self.session.host.taskRepoNotifications(self.id, data)
        return [uploadpath, repo_files]


class taskRepoNotifications(BaseTaskHandler):
    Methods = ['taskRepoNotifications']
    _taskWeight = 0.1

    def handler(self, recipient, data):
        read_config()
        data['from_addr'] = self.options.from_addr
        repo_urls = data['repo_urls'].copy()
        data['repo_urls'] = ''
        for rf in repo_urls:
            if '.repo' in rf:
                data['repofile'] = rf
            else:
                data['repo_urls'] += '%s\n' % rf

        if data['old_repodir']:
            data['old_repodir_msg'] = (f"\nThis is latest version of repo. When you would like"
                                       f" to use original version of repo, please use "
                                       f"{data['old_repodir']}\n")
        else:
            data['old_repodir_msg'] = ''
        data['ticketlink'] = config['ticketlink']
        data['sourcecodelink'] = config['sourcecodelink']
        data['repolifetime'] = config['repo_lifetime']
        data['build'] = '-'.join(data['nvr'].split('-')[:-2])
        data['recipient'] = recipient
        message = config['email_template'] % data

        # ensure message is in UTF-8
        message = koji.fixEncoding(message)
        # binary for python3
        if six.PY3:
            message = message.encode('utf8')
        server = smtplib.SMTP(self.options.smtphost)
        if self.options.smtp_user is not None and self.options.smtp_pass is not None:
            server.login(self.options.smtp_user, self.options.smtp_pass)
        # server.set_debuglevel(True)
        server.sendmail(data['from_addr'], recipient, message.decode())
        server.quit()

        return 'sent notification of taskrepo %s to: %s' % (self.id, recipient)
