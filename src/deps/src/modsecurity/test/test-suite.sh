#!/usr/bin/env bash

cd test 1> /dev/null

length=$(($#-1))
array=${@:1:$length}

PARAM=$array
FILE=${@: -1}

if [[ $FILE == *"test-cases/regression/"* ]]
then
    AMOUNT=$(./regression_tests countall ../$FILE)
    RET=$?
    if [ $RET -ne 0 ]; then
        echo ":test-result: SKIP: json is not enabled. (regression/$RET) ../$FILE"
        exit 0
    fi

    for i in `seq 1 $AMOUNT`; do
        $VALGRIND $PARAM ./regression_tests ../$FILE:$i
        RET=$?
        if [ $RET -ne 0 ]; then
            echo ":test-result: FAIL possible segfault/$RET: ../$FILE:$i"
        fi
        echo $VALGRIND $PARAM ./regression_tests ../$FILE:$i
    done;
elif [[ $FILE == *"rules_set/rules_set_load_order_test.cc" ]]
then
    $VALGRIND $PARAM ./rules_set_load_order_tests
    RET=$?
    if [ $RET -eq 127 ]; then
        echo ":test-result: SKIP: test utilities are not built. (rules_set/$RET)"
    elif [ $RET -gt 1 ]; then
        echo ":test-result: FAIL possible segfault: (rules_set/$RET)"
    fi
elif [[ $FILE == *"shared_files/shared_files_lock_test.cc" ]]
then
    # forks and times its children: run it without valgrind
    ./shared_files_lock_tests
    RET=$?
    if [ $RET -eq 127 ]; then
        echo ":test-result: SKIP: test utilities are not built. (shared_files/$RET)"
    elif [ $RET -eq 142 ]; then
        echo ":test-result: FAIL timeout: (shared_files/$RET)"
    elif [ $RET -gt 1 ]; then
        echo ":test-result: FAIL possible segfault: (shared_files/$RET)"
    fi
else
      $VALGRIND $PARAM ./unit_tests ../$FILE
      RET=$?
      if [ $RET -eq 127 ]
      then
          echo ":test-result: SKIP: json is not enabled. (unit/$RET) ../$FILE"
      elif [ $RET -ne 0 ]
      then
          echo ":test-result: FAIL possible segfault: (unit/$RET) ../$FILE"
      fi
fi

cd - 1> /dev/null
