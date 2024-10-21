#!/usr/bin/env bash

set -e

PIP_CMD=${PIP_CMD:=pip3}

echo ". /usr/share/git-core/contrib/completion/git-prompt.sh" >> ~/.bashrc
echo "export PS1='[\[\e[34m\]\W\[\e[35m\]\$(__git_ps1 \" %s\")\[\e[00m\]]$\[\e[00m\] '" >> ~/.bashrc

$PIP_CMD install -r requirements.txt
