#!/bin/sh
# Approver for the @inspectFile verdict tests. The verdict is the first
# byte of the output, whatever the exit status.

case "$1" in
    reject-exit-1)
        echo "0 rejected"
        exit 1
        ;;
    approve-exit-1)
        echo "1 approved"
        exit 1
        ;;
    reject-killed)
        echo "0 rejected"
        kill -9 $$
        ;;
    reject-one-byte)
        printf 0
        exit 0
        ;;
    no-output)
        exit 0
        ;;
esac

echo "1 approved"
exit 0
