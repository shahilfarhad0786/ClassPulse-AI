"""Probe actual CUDA execution before selecting the recording worker device."""
import os

def select(torch):
    torch.set_num_threads(max(1,min(6,(os.cpu_count() or 4)//2)))
    try:
        if torch.cuda.is_available():
            from torchvision.ops import nms
            nms(torch.tensor([[0.,0.,1.,1.]],device="cuda:0"),torch.ones(1,device="cuda:0"),.5)
            torch.cuda.synchronize(0)
            print("ClassPulse GPU:",torch.cuda.get_device_name(0),flush=True)
            return 0
    except Exception as error:
        print("GPU check failed:",str(error)[:180],flush=True)
    print("ClassPulse CPU mode. No usable CUDA device.",flush=True)
    return "cpu"

if __name__=="__main__":
    import torch
    select(torch)
