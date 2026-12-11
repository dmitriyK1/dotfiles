# chezmoi:modify-template
# Tide's async workers also load config.fish, so keep prompt settings outside
# the interactive block. The bootstrap script supplies the Lean preset.
set -g tide_left_prompt_items pwd git newline character
set -g tide_right_prompt_items status cmd_duration context jobs node python time
set -g tide_jobs_number_threshold 1
set -g tide_time_format '%a %d-%m-%Y [%H:%M]'
set -gx VIRTUAL_ENV_DISABLE_PROMPT true
# Keep uv environments independent of Homebrew Python cleanup.
set -gx UV_MANAGED_PYTHON true
# set -g fish_hybrid_key_bindings

source ~/.config/fish/.fish_variables

if status --is-interactive
    # Commands to run in interactive sessions
    set -g fish_greeting

    # Kitty handles long-command notifications itself; avoid duplicate done alerts.
    # conf.d/done.fish loads before config.fish, so remove its event handlers here.
    if set -q KITTY_WINDOW_ID
        functions --erase __done_started __done_ended
    end

    source ~/.config/fish/.fish_functions

    # defining aliases takes ~30 ms per shell, so cache them as plain function definitions,
    # followed by the abbrs from the same files;
    # Rebuild when either file changes, including creation/deletion of the local file.
    set -l alias_file ~/.config/fish/.fish_aliases
    set -l alias_cache ~/.cache/fish/aliases.fish
    set -l alias_local_state missing
    test -f $alias_file.local; and set alias_local_state present
    set -l alias_key "# aliases-v1 local=$alias_local_state"
    set -l alias_header
    test -f $alias_cache; and read alias_header <$alias_cache
    set -l alias_cache_valid false
    if test -f $alias_file; and test "$alias_header" = "$alias_key"; and not test $alias_file -nt $alias_cache; and not test $alias_file.local -nt $alias_cache
        set alias_cache_valid true
    else
        # alias-defined functions are the only ones whose --details is "-". An abbr would shadow
        # a same-named alias, so drop it to let .fish_aliases.local override an abbr with an alias
        if command mkdir -p ~/.cache/fish
            set -l alias_tmp (command mktemp "$alias_cache.XXXXXX")
            if test -n "$alias_tmp"
                if fish --no-config -c 'source $argv[1]; or exit $status
                    printf "%s\n" $argv[2]
                    for f in (functions --all --names)
                        test "$(functions --details $f)" = "-"; or continue
                        functions $f
                        abbr -q -- $f; and abbr -e -- $f
                    end
                    abbr --show' $alias_file $alias_key >$alias_tmp
                    if command mv -- $alias_tmp $alias_cache
                        set alias_cache_valid true
                    end
                end
                test -f $alias_tmp; and command rm -f -- $alias_tmp
            end
        end
    end
    if test $alias_cache_valid = true
        source $alias_cache
    else
        echo "fish: could not rebuild aliases cache; loading source definitions" >&2
        source $alias_file
    end

    # Option-G: show Git log and preserve the current commandline, like Option-L.
    bind alt-g '__fish_echo gl'

    # Option-S: show Git status and preserve the current commandline, like Option-L.
    bind alt-s '__fish_echo git status'

    # Option-Shift-S: toggle a sudo prefix on the current commandline.
    function __fish_toggle_sudo_prefix
        set -l buffer (commandline)
        if string match --quiet --regex '^sudo(\s|$)' -- $buffer
            commandline --replace (string replace --regex '^sudo\s*' '' -- $buffer)
        else
            commandline --replace "sudo $buffer"
        end
    end
    bind alt-S __fish_toggle_sudo_prefix

    [ -f $HOME/.config/fish/config.local.fish ]; and source $HOME/.config/fish/config.local.fish

    # Optional: fish 4 already emits OSC 133 prompt marks; this adds iTerm's host/user tracking.
    # Install with `curl -L https://iterm2.com/shell_integration/fish -o ~/.iterm2_shell_integration.fish`,
    # not iTerm2 > Install Shell Integration, which may edit this chezmoi-managed file.
    test -e {$HOME}/.iterm2_shell_integration.fish; and source {$HOME}/.iterm2_shell_integration.fish

    # Print the path of a cached copy of a tool's generated init script, so it isn't regenerated
    # on every start; rebuilt when the tool is upgraded (its resolved path changes) or the init
    # command changes. Sourced by the caller so the script runs at top level, not in this function
    function __cached_init
        set -l bin (command -s $argv[1]); or return
        set -l key "# "(path resolve $bin)" $argv"
        # The zoxide wrapper delegates init; invalidate its cache on Homebrew upgrades too.
        if test $argv[1] = zoxide
            set key "$key native="(path resolve /opt/homebrew/bin/zoxide)
        end
        set -l cache ~/.cache/fish/init-$argv[1].fish
        set -l first
        if not test -f $cache; or not read first <$cache; or test "$first" != "$key"
            set -l out (command $argv); or return
            command mkdir -p ~/.cache/fish; or return
            set -l tmp (command mktemp "$cache.XXXXXX"); or return
            printf '%s\n' $key $out >$tmp
            and command mv -- $tmp $cache
            set -l cache_status $status
            test -f $tmp; and command rm -f -- $tmp
            test $cache_status -eq 0; or return $cache_status
        end
        echo $cache
    end

    # fzf before atuin so atuin's ctrl-r binding wins over fzf-history-widget
    set -l init (__cached_init fzf --fish); and source $init
    set -l init (__cached_init atuin init fish); and source $init
    # Keep Ctrl-T for files even when Atuin's cached init binds it to AI resume.
    if functions -q fzf-file-widget
        bind ctrl-t fzf-file-widget
        bind -M insert ctrl-t fzf-file-widget
    end
    # zoxide provides `j` and `ji`; ~/.local/bin/zoxide adds fuzzy query fallback for
    # both `j` and Superfile's zoxide panel, while retaining native matches first.
    set -l init (__cached_init zoxide init fish --cmd j); and source $init
    functions -e __cached_init

    # caniuse --completion-fish | source

    # Generates shell code to override your shell's "command not found" handler with one that calls npx
    # source (npx --shell-auto-fallback fish | psub)

    # function tere
    #     set --local result (command tere --normal-search-anywhere --mouse=on $argv)
    #     [ -n "$result" ]; and cd -- "$result"
    # end

    # source (pyenv init -|psub)

    #function fish_exit --on-event fish_exit
    #    atuin sync -f >/dev/null 2>&1
    #end
end

# activate https://github.com/adambrenecki/virtualfish
# eval (python3 -m virtualfish)
# Aikido Endpoint Protection appends certificate trust blocks below and restores them if removed, so keep them from the current file.{{ .chezmoi.stdin | regexFind `(?s)\n+# aikido-.*` | trimSuffix "\n" }}
