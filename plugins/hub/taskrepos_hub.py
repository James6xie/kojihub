# koji hub plugin
# There is a kojid plugin that goes with this hub plugin. The kojid builder
# plugin has a config file.  This hub plugin has no config file.


import logging
import os

import koji
import kojihub
from koji.context import context
from koji.plugin import export_in, callback
from koji.util import joinpath, safer_move, rmtree

__all__ = ('taskrepos', 'taskRepoNotifications', 'taskRepoDone')


logger = logging.getLogger('koji.hub')


@export_in('host')
def taskRepoDone(task_id, repos, repodir_nvr, topurl, task_link):
    repo_urls = []
    old_repodir = None
    nvr_dir = '/'.join(repodir_nvr.split('/')[1:]) + '/'
    for rp, fn in repos:
        src = joinpath(koji.pathinfo.work(), rp, fn).replace('/.', '/')
        task_dir = joinpath(koji.pathinfo.topdir, 'repos-tasks', 'tasks', str(task_id % 10000),
                            str(task_id), rp.split(nvr_dir)[1]).replace('/.', '/')
        taskfile = joinpath(task_dir, fn).replace('/.', '/')
        koji.ensuredir(task_dir)
        if not os.path.exists(src):
            raise koji.GenericError("uploaded file missing: %s" % src)
        safer_move(src, taskfile)
        repo_urls.append(taskfile)

    if task_link:
        task_dir_with_id = joinpath(
            koji.pathinfo.topdir, 'repos-tasks', 'tasks', str(task_id % 10000), str(task_id))
        reponvr_dir = joinpath(koji.pathinfo.topdir, 'repos-tasks', repodir_nvr)
        koji.ensuredir(reponvr_dir)
        if os.path.islink(reponvr_dir) or os.path.isfile(reponvr_dir):
            old_repodir = os.readlink(reponvr_dir)
            os.remove(reponvr_dir)
        elif os.path.isdir(reponvr_dir):
            rmtree(reponvr_dir)
        os.symlink(task_dir_with_id, reponvr_dir)

    for i in range(0, len(repo_urls)):
        if task_link:
            repo_urls[i] = repo_urls[i].replace(
                joinpath(koji.pathinfo.topdir, 'repos-tasks', 'tasks', str(task_id % 10000),
                         str(task_id)), reponvr_dir)
        repo_urls[i] = repo_urls[i].replace(koji.pathinfo.topdir, topurl)

    if task_link:
        files_dir = reponvr_dir
    else:
        files_dir = joinpath(
            koji.pathinfo.topdir, 'repos-tasks', 'tasks', str(task_id % 10000), str(task_id))

    koji.util.rmtree(joinpath(
        koji.pathinfo.work(), '/'.join(rp.split(str(task_id))[:1]), str(task_id)))
    return repo_urls, files_dir, old_repodir
    #return files_dir, old_repodir
    #return repo_urls


@callback('postTaskStateChange')
def taskrepos(cbtype, *args, **kws):
    if kws['attribute'] != 'state':
        return
    task_id = kws['info']['id']
    task = kojihub.Task(task_id)
    taskinfo = task.getInfo()
    if taskinfo['method'] != 'build' or taskinfo['state'] != koji.TASK_STATES['CLOSED']:
        return
    task_link = True

    kojihub.make_task('taskrepos', [task_id, task_link])


@export_in('host')
def taskRepoNotifications(task_id, data):
    if context.opts.get('DisableNotifications'):
        return
    email_domain = context.opts['EmailDomain']
    email = f"{data['owner']}@{email_domain}"

    data['task_id'] = task_id
    kojihub.make_task('taskRepoNotifications', [email, data])
