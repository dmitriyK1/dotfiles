# Git signing needs agent keys before SSH can trigger AddKeysToAgent.
if status is-interactive; and test -S "$SSH_AUTH_SOCK"
    /usr/bin/ssh-add -q --apple-load-keychain
end
